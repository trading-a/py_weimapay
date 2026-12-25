"""add system configs

Revision ID: c6a1f4d2b8e7
Revises: 9f2c6d4a8b71
Create Date: 2026-12-25 11:05:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c6a1f4d2b8e7"
down_revision: Union[str, None] = "9f2c6d4a8b71"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ctl_system_configs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("config_key", sa.String(length=100), nullable=False),
        sa.Column("config_value", sa.Text(), nullable=True),
        sa.Column("config_group", sa.String(length=50), nullable=False),
        sa.Column("value_type", sa.String(length=20), nullable=False),
        sa.Column("is_builtin", sa.Boolean(), nullable=False),
        sa.Column("remark", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("config_key"),
    )
    op.create_index(
        "ix_ctl_system_configs_config_group",
        "ctl_system_configs",
        ["config_group"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ctl_system_configs_config_group",
        table_name="ctl_system_configs",
    )
    op.drop_table("ctl_system_configs")
