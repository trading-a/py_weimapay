"""add app push logs

Revision ID: c2d6e4f8a1b3
Revises: b8f3a1d6c9e2
Create Date: 2026-12-24 02:35:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c2d6e4f8a1b3"
down_revision: Union[str, None] = "b8f3a1d6c9e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pay_app_push_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("mid", sa.String(length=80), nullable=False),
        sa.Column("channel_type", sa.Integer(), nullable=True),
        sa.Column("price_text", sa.String(length=32), nullable=False),
        sa.Column("timestamp_text", sa.String(length=32), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("response_code", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("request_method", sa.String(length=8), nullable=False),
        sa.Column("request_url", sa.String(length=800), nullable=False),
        sa.Column("client_ip", sa.String(length=45), nullable=False),
        sa.Column("request_headers", sa.Text(), nullable=False),
        sa.Column("request_params", sa.Text(), nullable=False),
        sa.Column("request_body", sa.Text(), nullable=False),
        sa.Column("response_body", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("merchant_id", sa.Integer(), nullable=True),
        sa.Column("app_id", sa.Integer(), nullable=True),
        sa.Column("payment_id", sa.Integer(), nullable=True),
        sa.Column("notification_job_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("pay_app_push_logs", schema=None) as batch_op:
        batch_op.create_index("ix_app_push_created", ["created_at"], unique=False)
        batch_op.create_index("ix_app_push_outcome", ["outcome", "created_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("pay_app_push_logs", schema=None) as batch_op:
        batch_op.drop_index("ix_app_push_outcome")
        batch_op.drop_index("ix_app_push_created")
    op.drop_table("pay_app_push_logs")

