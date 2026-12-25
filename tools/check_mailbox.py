"""Imports every real statement from the mailbox into a temporary database, then deletes it.

Prints only counts and pass/fail, never descriptions or amounts.

    cd apps/api && uv run python ../../tools/check_mailbox.py
"""

import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

API = Path(__file__).resolve().parents[1] / "apps/api"
sys.path.insert(0, str(API / "src"))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, func, make_url, select, text  # noqa: E402

from kinbudget_api.config import get_settings  # noqa: E402

NAME = "kinbudget_check"


def check() -> bool:
    from kinbudget_api.db import new_session
    from kinbudget_api.models import (
        AccountType,
        EmailMessage,
        StatementImport,
        Transaction,
    )
    from kinbudget_api.services import ledger, mail_sync, statements
    from kinbudget_api.services.seed import seed

    gateway = mail_sync.configured_gateway()
    if gateway is None:
        print("The Gmail gateway is not set up.")
        return False
    with new_session() as session, session.begin():
        seed(session)
    print("statements found:", mail_sync.run(gateway))
    with new_session() as session, session.begin():
        print(
            "emails:", dict(Counter(m.status.value for m in session.scalars(select(EmailMessage))))
        )
        items = session.scalars(
            select(StatementImport).order_by(StatementImport.period_start)
        ).all()
        good = bool(items)
        for item in items:
            notes = [*item.problems, *statements.warnings(session, item)]
            if not item.problems:
                statements.commit(session, item)
            good &= not notes
            result = "; ".join(notes) or "PASS"
            print(f"  {item.period_start} to {item.period_end}: {len(item.lines)} rows, {result}")
        committed = [item for item in items if not item.problems]
        if not committed:
            return False
        bank = ledger.account(session, AccountType.BANK)
        in_bank = Transaction.account_id == bank.id
        total = int(session.scalar(select(func.sum(Transaction.amount_cents)).where(in_bank)) or 0)
        adds_up = (committed[0].opening_cents or 0) + total == committed[-1].closing_cents
        print("first opening + all transactions = last closing:", "PASS" if adds_up else "FAIL")
        states = session.scalars(select(Transaction.status).where(in_bank))
        print("classified:", dict(Counter(state.value for state in states)))
    again = mail_sync.run(gateway)
    print("second check adds:", again)
    return good and adds_up and again == 0


def main() -> int:
    os.chdir(API)
    settings = get_settings()
    url = make_url(settings.database_url)
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection, tempfile.TemporaryDirectory() as folder:
        connection.execute(text(f"DROP DATABASE IF EXISTS {NAME}"))
        connection.execute(text(f"CREATE DATABASE {NAME}"))
        try:
            settings.database_url = url.set(database=NAME).render_as_string(hide_password=False)
            settings.data_dir = Path(folder)
            command.upgrade(Config("alembic.ini"), "head")
            good = check()
            from kinbudget_api.db import get_engine

            get_engine().dispose()
        finally:
            connection.execute(text(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)"))
    print("RESULT:", "PASS" if good else "FAIL")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
