# Copyright (c) 2026 SAFEHR Data
"""Create a local account interactively from a trusted terminal."""

import argparse
import getpass
import sqlite3
import sys
import warnings

from pixl_validate import auth


def main() -> int:
    """Prompt for account details and create the user in the configured database."""
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--admin", action="store_true", help="Create an administrator.")
    group.add_argument(
        "--ensure-admin",
        action="store_true",
        help="Create the first administrator if no administrator exists.",
    )
    args = parser.parse_args()
    if args.ensure_admin:
        try:
            database = auth.admin_database()
            if database.exists() and auth.list_users(database):
                return 0
        except (auth.AuthError, sqlite3.Error, OSError) as exc:
            sys.stderr.write(f"Could not check administrator accounts: {exc}\n")
            return 1
        sys.stdout.write("No administrator exists. Create the first administrator.\n")
    if not sys.stdin.isatty():
        sys.stderr.write("An interactive terminal is required.\n")
        return 1
    try:
        is_admin = args.admin or args.ensure_admin
        username = (
            input("Username [admin]: ").strip() or "admin"
            if is_admin
            else input("Username: ")
        )
        email = input("Email: ")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Password: ")
            confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            msg = "Passwords do not match."
            raise auth.AuthError(msg)  # noqa: TRY301 - Report with other account errors.
        database = auth.admin_database() if is_admin else auth.auth_database()
        name = auth.provision_user(
            database, username=username, email=email, password=password
        )
    except (auth.AuthError, sqlite3.Error, OSError, getpass.GetPassWarning) as exc:
        sys.stderr.write(f"Could not create account: {exc}\n")
        return 1
    except EOFError, KeyboardInterrupt:
        sys.stderr.write("\nAccount creation cancelled.\n")
        return 1
    sys.stdout.write(f"Account created for {name}.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
