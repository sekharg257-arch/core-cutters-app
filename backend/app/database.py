"""SQLAlchemy database engine and session management."""

from pathlib import Path
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import get_settings, normalize_database_url


def build_engine(database_url: str | None) -> Engine:
    """Create a SQLAlchemy 2.0 engine configured for SQLite (WAL) or PostgreSQL."""
    database_url = normalize_database_url(database_url)
    if database_url.startswith("sqlite"):
        if database_url.startswith("sqlite:////"):
            db_path = Path("/" + database_url[len("sqlite:////") :])
            try:
                db_path.parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        eng = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            future=True,
        )
        if ":memory:" not in database_url:
            @event.listens_for(eng, "connect")
            def _set_sqlite_wal_mode(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
                cursor = dbapi_connection.cursor()
                try:
                    cursor.execute("PRAGMA journal_mode=WAL")
                    cursor.execute("PRAGMA synchronous=NORMAL")
                    cursor.execute("PRAGMA busy_timeout=5000")
                except Exception:
                    pass
                finally:
                    cursor.close()
        return eng
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


settings = get_settings()
engine = build_engine(settings.resolved_database_url())
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def get_db():
    """Yield a transactional database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
