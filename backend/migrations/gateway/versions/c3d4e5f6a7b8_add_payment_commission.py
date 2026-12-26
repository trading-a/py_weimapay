"""add payment commission fields

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-26 18:10:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("pay_payments") as batch_op:
        batch_op.add_column(
            sa.Column(
                "commission_rate_bps",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
        batch_op.add_column(sa.Column("commission_amount", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "commission_refunded_amount",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
    op.get_bind().execute(
        sa.text(
            "UPDATE pay_payments SET commission_rate_bps = 0, "
            "commission_amount = COALESCE(commission_amount, 0), "
            "commission_refunded_amount = 0"
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("pay_payments") as batch_op:
        batch_op.drop_column("commission_refunded_amount")
        batch_op.drop_column("commission_amount")
        batch_op.drop_column("commission_rate_bps")
