"""Runs the real app on an empty test database, for the browser tests."""

import os
import shutil
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[1]
WEB = API.parent / "web"
WORK = WEB / "test-results" / "server"
sys.path[:0] = [str(API / "src"), str(API)]
os.chdir(API)

shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
BASE = "postgresql+psycopg://kinbudget:kinbudget@localhost:5433/"
os.environ |= {
    "KINBUDGET_DATABASE_URL": BASE + "kinbudget_e2e",
    "KINBUDGET_DATA_DIR": str(WORK / "data"),
    "KINBUDGET_WEB_DIR": str(WEB / "dist"),
    "KINBUDGET_COOKIE_SECURE": "false",
    "KINBUDGET_GMAIL_SERVICE_URL": "",
    "KINBUDGET_SETUP_PASSWORD": "browser test password",
}

import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from kinbudget_api.setup import main as setup  # noqa: E402
from tests.pdfs import march  # noqa: E402

april = march(
    number=8,
    period=("01/04/2026", "30/04/2026"),
    opening=march().closing,
    rows=[("10/04/2026", "MERCADO AZUL", -2_000)],
    holds=[],
)
for name, fake in {"march": march(), "april": april, "broken": march(wrong_balance_at=3)}.items():
    (WORK / f"{name}.pdf").write_bytes(fake.pdf())

with create_engine(BASE + "kinbudget", isolation_level="AUTOCOMMIT").connect() as connection:
    connection.execute(text("DROP DATABASE IF EXISTS kinbudget_e2e WITH (FORCE)"))
    connection.execute(text("CREATE DATABASE kinbudget_e2e"))
command.upgrade(Config("alembic.ini"), "head")
setup()
uvicorn.run("kinbudget_api.main:app", port=8021, log_level="warning")
