import os
from collections.abc import Iterator
from pathlib import Path

os.environ["KINBUDGET_DATABASE_URL"] = os.environ.get(
    "KINBUDGET_TEST_DATABASE_URL",
    "postgresql+psycopg://kinbudget:kinbudget@localhost:5433/kinbudget_test",
)
os.environ["KINBUDGET_COOKIE_SECURE"] = "false"
os.environ["KINBUDGET_GMAIL_SERVICE_URL"] = ""

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from kinbudget_api.config import get_settings
from kinbudget_api.db import get_engine, new_session
from kinbudget_api.main import app
from kinbudget_api.models import Base, User
from kinbudget_api.routers.auth import limiter
from kinbudget_api.services.auth import hash_password
from kinbudget_api.services.seed import seed

PASSWORD = "correct horse battery"
PASSWORD_HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def schema() -> None:
    assert get_engine().url.database == "kinbudget_test"
    with get_engine().begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")


@pytest.fixture(autouse=True)
def clean(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    limiter._failures.clear()
    tables = ", ".join(Base.metadata.tables)
    with new_session() as session, session.begin():
        session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        seed(session)
        session.add(User(username="family", password_hash=PASSWORD_HASH))


@pytest.fixture
def anonymous() -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


@pytest.fixture
def api(anonymous: TestClient) -> TestClient:
    answer = anonymous.post("/api/auth/login", json={"username": "family", "password": PASSWORD})
    assert answer.status_code == 200
    return anonymous
