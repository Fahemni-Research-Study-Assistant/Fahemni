"""Give an account a new password. The app cannot send emails, so whoever runs it does this:

    docker compose exec api python -m app.reset_password student@example.com
"""

import sys
from getpass import getpass

from sqlalchemy import select

from app.account_models import User
from app.accounts import set_password
from app.database import SessionLocal


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python -m app.reset_password EMAIL")
        return 2
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == sys.argv[1].strip().lower()))
        if user is None:
            print("There is no account with this email.")
            return 1
        password = getpass("New password (at least 8 characters): ")
        if len(password) < 8:
            print("The password is too short. Nothing was changed.")
            return 1
        set_password(db, user, password)
        db.commit()
    print("The password was changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
