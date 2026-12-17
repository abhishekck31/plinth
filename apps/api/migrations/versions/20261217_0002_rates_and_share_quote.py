"""workspace rate card and quote on share links

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17 18:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("workspaces") as b:
        b.add_column(sa.Column("rates", sa.JSON(), nullable=True))
    with op.batch_alter_table("projects") as b:
        b.add_column(sa.Column("share_quote", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("projects") as b:
        b.drop_column("share_quote")
    with op.batch_alter_table("workspaces") as b:
        b.drop_column("rates")
