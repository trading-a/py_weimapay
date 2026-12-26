"""add merchant wallet tables and recharge payment fields

Revision ID: b2c3d4e5f6a7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-26 14:10:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("pay_payments") as batch_op:
        batch_op.add_column(
            sa.Column(
                "business_type",
                sa.String(length=16),
                nullable=False,
                server_default="payment",
            )
        )
        batch_op.add_column(
            sa.Column("beneficiary_merchant_id", sa.Integer(), nullable=True)
        )
        batch_op.create_index("ix_pay_payments_business_type", ["business_type"])
        batch_op.create_index(
            "ix_pay_payments_beneficiary_merchant_id", ["beneficiary_merchant_id"]
        )

    op.create_table(
        "pay_merchant_wallets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("merchant_id", sa.Integer(), nullable=False),
        sa.Column("balance", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("merchant_id", name="uq_merchant_wallet_merchant"),
    )

    op.create_table(
        "pay_wallet_ledger",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("public_id", sa.String(length=48), nullable=False),
        sa.Column("merchant_id", sa.Integer(), nullable=False),
        sa.Column("bill_type", sa.String(length=24), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("balance_after", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="CNY"),
        sa.Column("payment_id", sa.Integer(), nullable=True),
        sa.Column("payment_public_id", sa.String(length=48), nullable=False, server_default=""),
        sa.Column("reference_no", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("evidence_no", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("operator_admin_id", sa.Integer(), nullable=True),
        sa.Column("operator_name", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("reason", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id", name="uq_wallet_ledger_public_id"),
        sa.UniqueConstraint("idempotency_key", name="uq_wallet_ledger_idempotency"),
    )
    with op.batch_alter_table("pay_wallet_ledger") as batch_op:
        batch_op.create_index("ix_wallet_ledger_merchant_created", ["merchant_id", "created_at"])
        batch_op.create_index("ix_pay_wallet_ledger_merchant_id", ["merchant_id"])
        batch_op.create_index("ix_pay_wallet_ledger_bill_type", ["bill_type"])


def downgrade() -> None:
    op.drop_table("pay_wallet_ledger")
    op.drop_table("pay_merchant_wallets")
    with op.batch_alter_table("pay_payments") as batch_op:
        batch_op.drop_index("ix_pay_payments_beneficiary_merchant_id")
        batch_op.drop_index("ix_pay_payments_business_type")
        batch_op.drop_column("beneficiary_merchant_id")
        batch_op.drop_column("business_type")
