"""add merchant commission rate

Revision ID: a4b5c6d7e8f9
Revises: f3c4d5e6f7a8
Create Date: 2026-12-26 18:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4b5c6d7e8f9"
down_revision: Union[str, None] = "f3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ctl_merchants") as batch_op:
        batch_op.add_column(
            sa.Column(
                "commission_rate_bps",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
    op.get_bind().execute(sa.text("UPDATE ctl_merchants SET commission_rate_bps = 0"))


def downgrade() -> None:
    with op.batch_alter_table("ctl_merchants") as batch_op:
        batch_op.drop_column("commission_rate_bps")
