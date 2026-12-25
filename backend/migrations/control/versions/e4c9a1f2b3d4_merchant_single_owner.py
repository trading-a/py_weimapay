"""merchant single owner

Revision ID: e4c9a1f2b3d4
Revises: c6a1f4d2b8e7
Create Date: 2026-12-25 16:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4c9a1f2b3d4"
down_revision: Union[str, None] = "c6a1f4d2b8e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Replace merchant memberships with a single owning user.

    Existing merchants keep their earliest owner membership. Merchants without
    an owner membership fall back to the recorded creator. Anything still
    unresolved aborts the migration instead of creating an ownerless merchant.
    """
    with op.batch_alter_table("ctl_merchants") as batch_op:
        batch_op.add_column(sa.Column("owner_user_id", sa.Integer(), nullable=True))

    bind = op.get_bind()
    owner_rows = bind.execute(
        sa.text(
            "SELECT merchant_id, MIN(id) AS member_id "
            "FROM ctl_memberships WHERE role = 'owner' "
            "GROUP BY merchant_id ORDER BY merchant_id"
        )
    ).mappings().all()
    for row in owner_rows:
        owner_user_id = bind.execute(
            sa.text("SELECT user_id FROM ctl_memberships WHERE id = :member_id"),
            {"member_id": row["member_id"]},
        ).scalar()
        if owner_user_id is not None:
            bind.execute(
                sa.text(
                    "UPDATE ctl_merchants SET owner_user_id = :owner_user_id "
                    "WHERE id = :merchant_id"
                ),
                {"owner_user_id": owner_user_id, "merchant_id": row["merchant_id"]},
            )

    bind.execute(
        sa.text(
            "UPDATE ctl_merchants SET owner_user_id = created_by_user_id "
            "WHERE owner_user_id IS NULL AND created_by_user_id IS NOT NULL"
        )
    )
    unresolved = list(
        bind.execute(
            sa.text("SELECT id FROM ctl_merchants WHERE owner_user_id IS NULL ORDER BY id")
        ).scalars()
    )
    if unresolved:
        raise RuntimeError(
            "以下商户无法确定归属用户："
            + ", ".join(str(merchant_id) for merchant_id in unresolved)
            + "。请先补充所有者成员记录或创建人后重新执行迁移。"
        )

    with op.batch_alter_table("ctl_merchants") as batch_op:
        batch_op.alter_column(
            "owner_user_id", existing_type=sa.Integer(), nullable=False
        )
        batch_op.create_index(
            "ix_ctl_merchants_owner_user_id", ["owner_user_id"], unique=False
        )
        batch_op.drop_column("created_by_user_id")

    op.drop_table("ctl_memberships")


def downgrade() -> None:
    """Restore one owner membership per merchant.

    Non-owner memberships removed by the upgrade cannot be reconstructed.
    """
    op.create_table(
        "ctl_memberships",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("merchant_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "merchant_id", name="uq_member_user_merchant"),
    )
    op.create_index(
        "ix_ctl_memberships_merchant_id",
        "ctl_memberships",
        ["merchant_id"],
        unique=False,
    )
    op.create_index(
        "ix_ctl_memberships_user_id",
        "ctl_memberships",
        ["user_id"],
        unique=False,
    )
    with op.batch_alter_table("ctl_merchants") as batch_op:
        batch_op.add_column(sa.Column("created_by_user_id", sa.Integer(), nullable=True))

    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE ctl_merchants SET created_by_user_id = owner_user_id"
        )
    )
    bind.execute(
        sa.text(
            "INSERT INTO ctl_memberships "
            "(user_id, merchant_id, role, created_at, updated_at) "
            "SELECT owner_user_id, id, 'owner', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
            "FROM ctl_merchants"
        )
    )

    with op.batch_alter_table("ctl_merchants") as batch_op:
        batch_op.drop_index("ix_ctl_merchants_owner_user_id")
        batch_op.drop_column("owner_user_id")
