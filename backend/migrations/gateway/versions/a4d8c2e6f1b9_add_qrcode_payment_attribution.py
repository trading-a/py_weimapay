"""add qrcode payment attribution and payable amount

Revision ID: a4d8c2e6f1b9
Revises: c2d6e4f8a1b3
Create Date: 2026-12-25 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4d8c2e6f1b9"
down_revision: Union[str, None] = "c2d6e4f8a1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("pay_payments", schema=None) as batch_op:
        batch_op.add_column(sa.Column("order_amount", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("qrcode_public_id", sa.String(length=48), nullable=True))
        batch_op.add_column(
            sa.Column("qrcode_name", sa.String(length=100), nullable=False, server_default="")
        )
        batch_op.add_column(sa.Column("qr_mode", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("active_amount_key", sa.String(length=100), nullable=True))

    op.execute(sa.text("UPDATE pay_payments SET order_amount = amount WHERE order_amount IS NULL"))

    with op.batch_alter_table("pay_payments", schema=None) as batch_op:
        batch_op.alter_column("order_amount", existing_type=sa.Integer(), nullable=False)
        batch_op.create_unique_constraint(
            "uq_payment_active_amount", ["active_amount_key"]
        )
        batch_op.create_index(
            "ix_payment_qrcode_merchant_paid",
            ["merchant_id", "qrcode_public_id", "paid_at"],
            unique=False,
        )
        batch_op.create_index(
            "ix_payment_qrcode_app_created",
            ["app_id", "qrcode_public_id", "created_at"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("pay_payments", schema=None) as batch_op:
        batch_op.drop_index("ix_payment_qrcode_app_created")
        batch_op.drop_index("ix_payment_qrcode_merchant_paid")
        batch_op.drop_constraint("uq_payment_active_amount", type_="unique")
        batch_op.drop_column("active_amount_key")
        batch_op.drop_column("qr_mode")
        batch_op.drop_column("qrcode_name")
        batch_op.drop_column("qrcode_public_id")
        batch_op.drop_column("order_amount")
