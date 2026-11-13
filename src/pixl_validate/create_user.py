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
    argparse.ArgumentParser(description=__doc__).parse_args()
    if not sys.stdin.isatty():
        sys.stderr.write("An interactive terminal is required.\n")
        return 1
    try:
        username = input("Username: ")
        email = input("Email: ")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Password: ")
            confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            msg = "Passwords do not match."
            raise auth.AuthError(msg)  # noqa: TRY301 - Report with other account errors.
        name = auth.provision_user(
            auth.auth_database(), username=username, email=email, password=password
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
