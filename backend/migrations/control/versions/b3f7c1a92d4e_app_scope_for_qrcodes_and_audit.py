"""app scope for qrcodes and audit

Revision ID: b3f7c1a92d4e
Revises: 4479293c59d2
Create Date: 2026-12-24 17:50:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b3f7c1a92d4e"
down_revision: Union[str, None] = "4479293c59d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ctl_qrcodes", schema=None) as batch_op:
        batch_op.add_column(sa.Column("app_id", sa.Integer(), nullable=True))
        batch_op.create_index("ix_qrcode_merchant_app", ["merchant_id", "app_id"], unique=False)

    with op.batch_alter_table("ctl_audit_logs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("app_id", sa.Integer(), nullable=True))
        batch_op.create_index("ix_audit_scope_app", ["merchant_id", "app_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("ctl_audit_logs", schema=None) as batch_op:
        batch_op.drop_index("ix_audit_scope_app")
        batch_op.drop_column("app_id")

    with op.batch_alter_table("ctl_qrcodes", schema=None) as batch_op:
        batch_op.drop_index("ix_qrcode_merchant_app")
        batch_op.drop_column("app_id")
