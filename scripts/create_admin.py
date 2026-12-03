"""Create an admin account, or change an existing admin's password.

Usage (from the project root):
    python scripts/create_admin.py --username owner            # create, asks for password
    python scripts/create_admin.py --username owner --reset    # change password
    echo "$PASSWORD" | python scripts/create_admin.py --username owner --password-stdin

In Docker:
    docker compose exec app python scripts/create_admin.py --username owner
"""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.auth import MIN_PASSWORD_LENGTH, create_or_update_admin  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import init_db  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--username", required=True)
    parser.add_argument("--reset", action="store_true", help="change the password of an existing admin")
    parser.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
    args = parser.parse_args()

    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        print(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
        password = getpass.getpass("New password: ")
        if password != getpass.getpass("Repeat password: "):
            print("Passwords do not match.", file=sys.stderr)
            return 1

    settings = get_settings()
    engine, session_factory = init_db(settings.database_url)
    try:
        with session_factory() as db:
            create_or_update_admin(db, args.username, password, allow_update=args.reset)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    action = "Password updated" if args.reset else "Admin created"
    print(f"{action} for '{args.username}'. Existing sessions of this admin are now logged out.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
