"""Secure CLI to promote an existing active user to Platform Admin.

Usage (from backend/):
    .venv/bin/python -m app.promote_platform_admin --email admin@example.com
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
import sys

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.security import normalize_email
from app.database import SessionLocal
from app.models.models import User


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.promote_platform_admin",
        description=(
            "Promote an existing active user account to Platform Admin after "
            "explicit operator confirmation."
        ),
    )
    parser.add_argument(
        "--email",
        required=True,
        help="Email address of the existing active user account to promote.",
    )
    return parser


def promote_platform_admin(
    email: str,
    *,
    session_factory: Callable[[], Session] = SessionLocal,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> int:
    normalized = normalize_email(email)
    if not normalized or "@" not in normalized:
        output_fn("Error: Provide a valid email address.")
        return 1

    db: Session | None = None
    try:
        db = session_factory()
        user = db.query(User).filter(func.lower(User.email) == normalized).first()
        if user is None:
            output_fn(
                f"Error: No existing user found for '{normalized}'. "
                "This command never creates user accounts automatically."
            )
            return 1

        if not user.is_active:
            output_fn(
                f"Error: User id={user.id} ({user.email}) is inactive and cannot be "
                "promoted to Platform Admin."
            )
            return 1

        if user.is_platform_admin:
            output_fn(
                f"No changes made: user id={user.id} ({user.email}) is already a Platform Admin."
            )
            return 0

        target_user_id = user.id
        target_user_email = user.email
        # Close the initial read session before blocking on interactive operator input
        # so no database transaction or row lock is held open across input().
        db.close()
        db = None

        prompt = (
            f"Confirm promotion of user id={target_user_id} ({target_user_email}) to Platform Admin? "
            "Type 'yes' to confirm: "
        )
        try:
            confirmation = input_fn(prompt)
        except (EOFError, KeyboardInterrupt):
            output_fn("\nAborted: operator did not confirm promotion.")
            return 1

        if confirmation.strip().lower() != "yes":
            output_fn("Aborted: operator did not confirm promotion.")
            return 1

        db = session_factory()
        locked_user = (
            db.query(User)
            .populate_existing()
            .filter(User.id == target_user_id)
            .with_for_update()
            .first()
        )
        if locked_user is None:
            output_fn(
                f"Error: No existing user found for '{normalized}'. "
                "This command never creates user accounts automatically."
            )
            return 1
        if not locked_user.is_active:
            output_fn(
                f"Error: User id={locked_user.id} ({locked_user.email}) is inactive and cannot be "
                "promoted to Platform Admin."
            )
            return 1
        if locked_user.is_platform_admin:
            output_fn(
                f"No changes made: user id={locked_user.id} ({locked_user.email}) is already a Platform Admin."
            )
            return 0

        locked_user.is_platform_admin = True
        db.commit()
        output_fn(f"Promoted user id={locked_user.id} ({locked_user.email}) to Platform Admin.")
        return 0
    except SQLAlchemyError:
        if db is not None:
            try:
                db.rollback()
            except SQLAlchemyError:
                pass
        output_fn(
            "Error: Database is unavailable or the operation failed. "
            "Verify database connectivity and try again."
        )
        return 1
    finally:
        if db is not None:
            db.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return promote_platform_admin(args.email)


if __name__ == "__main__":
    sys.exit(main())
