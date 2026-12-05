"""SQLAlchemy database engine and session management."""

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import get_settings


def build_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy 2.0 engine configured for SQLite (WAL) or PostgreSQL."""
    if database_url.startswith("sqlite"):
        eng = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            future=True,
        )
        if ":memory:" not in database_url:
            @event.listens_for(eng, "connect")
            def _set_sqlite_wal_mode(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA busy_timeout=5000")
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
