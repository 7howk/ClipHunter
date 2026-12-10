"""Store each user's highlight threshold.

Revision ID: b91f2c7d0e13
Revises: a7c3e91d4b20
"""

import sqlalchemy as sa
from alembic import op

revision = "b91f2c7d0e13"
down_revision = "a7c3e91d4b20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("min_score", sa.Integer(), server_default="60", nullable=False)
    )
    op.create_check_constraint(op.f("ck_users_min_score"), "users", "min_score BETWEEN 0 AND 100")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_users_min_score"), "users", type_="check")
    op.drop_column("users", "min_score")
