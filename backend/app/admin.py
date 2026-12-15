import argparse
import getpass
import sys
import warnings

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.auth.passwords import hasher, normalize_username, validate_new_password
from app.auth.store import record, update_password
from app.config import load_settings


def bootstrap(db: Engine, username: str, password: str) -> None:
    username = normalize_username(username)
    password_hash = hasher.hash(validate_new_password(password))
    try:
        with db.begin() as connection:
            user_id = connection.execute(
                text("""
                    INSERT INTO auth_users (username, password_hash)
                    VALUES (:username, :password_hash) RETURNING id
                """),
                {"username": username, "password_hash": password_hash},
            ).scalar_one()
            record(connection, "bootstrap", "success", user_id)
    except IntegrityError:
        raise ValueError("An administrator already exists.") from None


def recover(db: Engine, username: str, password: str) -> None:
    username = normalize_username(username)
    password_hash = hasher.hash(validate_new_password(password))
    with db.begin() as connection:
        user_id = connection.execute(
            text("SELECT id FROM auth_users WHERE username = :username FOR UPDATE"),
            {"username": username},
        ).scalar_one_or_none()
        if user_id is None:
            raise ValueError("Administrator not found.")
        update_password(connection, user_id, password_hash)
        record(connection, "password_recovery", "success", user_id)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Manage the local NEXUS administrator."
    )
    parser.add_argument("action", choices=("bootstrap", "recover", "ensure"))
    args = parser.parse_args()
    try:
        interactive = sys.stdin.isatty()
        if not interactive and args.action != "ensure":
            raise ValueError("An interactive terminal is required.")
        db = create_engine(load_settings().database_url, hide_parameters=True)
        try:
            if args.action == "ensure":
                with db.connect() as connection:
                    if connection.execute(
                        text("SELECT EXISTS (SELECT 1 FROM auth_users)")
                    ).scalar_one():
                        return 0
                if not interactive:
                    raise ValueError(
                        "Run ./nexus from an interactive terminal to create an administrator."
                    )
            username = normalize_username(input("Administrator username: "))
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = validate_new_password(getpass.getpass("New password: "))
                if password != getpass.getpass("Confirm password: "):
                    raise ValueError("Passwords do not match.")
            operation = recover if args.action == "recover" else bootstrap
            operation(db, username, password)
        finally:
            db.dispose()
    except EOFError, KeyboardInterrupt, getpass.GetPassWarning:
        print("Password entry cancelled or unavailable.", file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(
            "Database operation failed. Check connectivity and migrations.",
            file=sys.stderr,
        )
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(
        "Password reset. Sessions revoked."
        if args.action == "recover"
        else "Administrator created."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
