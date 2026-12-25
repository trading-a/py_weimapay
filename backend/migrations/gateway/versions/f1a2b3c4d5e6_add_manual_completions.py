"""add manual completions

Revision ID: f1a2b3c4d5e6
Revises: a4d8c2e6f1b9
Create Date: 2026-12-26 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "a4d8c2e6f1b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pay_manual_completions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("payment_public_id", sa.String(length=48), nullable=False),
        sa.Column("merchant_id", sa.Integer(), nullable=False),
        sa.Column("app_id", sa.Integer(), nullable=False),
        sa.Column("previous_status", sa.String(length=24), nullable=False),
        sa.Column("outcome", sa.String(length=24), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("evidence_no", sa.String(length=120), nullable=False),
        sa.Column("operator_user_id", sa.Integer(), nullable=True),
        sa.Column("operator_email", sa.String(length=255), nullable=False),
        sa.Column("operator_display_name", sa.String(length=80), nullable=False),
        sa.Column("notification_job_id", sa.Integer(), nullable=True),
        sa.Column("request_method", sa.String(length=8), nullable=False),
        sa.Column("request_url", sa.String(length=800), nullable=False),
        sa.Column("request_headers", sa.Text(), nullable=False),
        sa.Column("request_body", sa.Text(), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("response_headers", sa.Text(), nullable=False),
        sa.Column("response_body", sa.Text(), nullable=False),
        sa.Column("response_body_truncated", sa.Boolean(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("pay_manual_completions", schema=None) as batch_op:
        batch_op.create_index(
            "ix_manual_completion_payment", ["payment_id", "created_at"], unique=False
        )
        batch_op.create_index(
            "ix_manual_completion_merchant", ["merchant_id", "created_at"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("pay_manual_completions", schema=None) as batch_op:
        batch_op.drop_index("ix_manual_completion_merchant")
        batch_op.drop_index("ix_manual_completion_payment")
    op.drop_table("pay_manual_completions")
