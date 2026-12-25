"""First-time setup: starting data and the family login. Run again to change the password.

uv run python -m kinbudget_api.setup
"""

import getpass
import os
import sys

from sqlalchemy import delete

from kinbudget_api.db import new_session
from kinbudget_api.models import LoginSession, User
from kinbudget_api.services.auth import find_user, hash_password
from kinbudget_api.services.seed import seed


def ask_password(username: str) -> str:
    """Asks until a password is entered twice the same. Ctrl+C stops."""
    while True:
        password = getpass.getpass(f"New password for '{username}': ")
        if not password:
            print("The password cannot be empty. Try again.", file=sys.stderr)
        elif getpass.getpass("Repeat it: ") != password:
            print("The passwords differ. Try again.", file=sys.stderr)
        else:
            return password


def main() -> int:
    username = os.environ.get("KINBUDGET_SETUP_USERNAME", "family")
    password = os.environ.get("KINBUDGET_SETUP_PASSWORD")
    if password is None:
        password = ask_password(username)
    elif not password:
        print("The password cannot be empty.", file=sys.stderr)
        return 1
    with new_session() as session, session.begin():
        seed(session)
        user = find_user(session, username)
        if user:
            user.password_hash = hash_password(password)
            session.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
        else:
            session.add(User(username=username, password_hash=hash_password(password)))
    print(f"Ready. Sign in as '{username}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
