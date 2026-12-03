"""Production configuration and account-bootstrap safety tests."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database import Base
from app.models import User
from app.pipeline import seed_database
from app.security import verify_password


def test_production_requires_unique_secrets_and_simulation_off():
    settings = Settings(
        environment="production",
        jwt_secret_key="j" * 32,
        device_api_key="d" * 32,
        sim_enabled_on_start=True,
    )

    with pytest.raises(RuntimeError, match="SIM_ENABLED_ON_START"):
        settings.validate_runtime_configuration()

    settings.sim_enabled_on_start = False
    settings.device_api_key = "core-cutters-dev-device-key"
    with pytest.raises(RuntimeError, match="DEVICE_API_KEY"):
        settings.validate_runtime_configuration()


def test_production_seeding_disables_default_accounts_and_bootstraps_admin(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'production.db'}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, future=True)
    db = session_factory()
    try:
        seed_database(db, seed_sim_baseline=False)
        seed_database(
            db,
            seed_sim_baseline=False,
            seed_demo_users=False,
            bootstrap_admin=("admin", "A-unique-bootstrap-password"),
        )

        users = {user.username: user for user in db.query(User).all()}
        assert users["admin"].is_active is True
        assert users["admin"].role == "admin"
        assert verify_password("A-unique-bootstrap-password", users["admin"].hashed_password)
        assert users["operator"].is_active is False
        assert users["viewer"].is_active is False
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
