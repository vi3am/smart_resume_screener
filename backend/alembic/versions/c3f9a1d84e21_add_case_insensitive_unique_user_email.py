"""enforce case-insensitive unique user emails

Revision ID: c3f9a1d84e21
Revises: b8d4e2c91a60
Create Date: 2026-11-19 14:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3f9a1d84e21"
down_revision: Union[str, Sequence[str], None] = "b8d4e2c91a60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    connection = op.get_bind()
    duplicate_groups = connection.execute(
        sa.text(
            """
            SELECT count(*)
            FROM (
                SELECT lower(btrim(email))
                FROM users
                GROUP BY lower(btrim(email))
                HAVING count(*) > 1
            ) AS duplicate_emails
            """
        )
    ).scalar_one()
    if duplicate_groups:
        raise RuntimeError(
            f"Cannot apply case-insensitive email uniqueness: found {duplicate_groups} "
            "case-insensitive duplicate email group(s) in users. Resolve duplicate "
            "accounts manually before re-running this migration."
        )

    op.execute(
        sa.text(
            """
            UPDATE users
            SET email = lower(btrim(email))
            WHERE email <> lower(btrim(email))
            """
        )
    )
    op.create_index(
        "uq_users_email_lower",
        "users",
        [sa.text("lower(email)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_users_email_lower", table_name="users")
