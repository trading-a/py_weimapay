"""require qrcode app ownership

Revision ID: 9f2c6d4a8b71
Revises: b3f7c1a92d4e
Create Date: 2026-12-24 18:30:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9f2c6d4a8b71"
down_revision: Union[str, None] = "b3f7c1a92d4e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Require every QR code to belong to one application.

    A merchant with exactly one app has only one possible owner; assign that
    deterministic case. Anything else is left for an explicit operator mapping
    and aborts the migration rather than guessing.
    """
    bind = op.get_bind()
    rows = (
        bind.execute(
            sa.text(
                "SELECT id, merchant_id, public_id FROM ctl_qrcodes "
                "WHERE app_id IS NULL ORDER BY id"
            )
        )
        .mappings()
        .all()
    )
    unresolved: list[str] = []
    for row in rows:
        app_ids = list(
            bind.execute(
                sa.text("SELECT id FROM ctl_apps WHERE merchant_id = :merchant_id"),
                {"merchant_id": row["merchant_id"]},
            ).scalars()
        )
        if len(app_ids) == 1:
            bind.execute(
                sa.text("UPDATE ctl_qrcodes SET app_id = :app_id WHERE id = :qr_id"),
                {"app_id": app_ids[0], "qr_id": row["id"]},
            )
        else:
            unresolved.append(row["public_id"])
    if unresolved:
        raise RuntimeError(
            "存在无法唯一确认所属应用的二维码："
            + ", ".join(unresolved)
            + "。请运行 python -m app.cli assign-unowned-qrcodes "
            "--map <二维码公开ID>=<应用公开ID> --apply 后重新执行迁移。"
        )

    with op.batch_alter_table("ctl_qrcodes", schema=None) as batch_op:
        batch_op.alter_column(
            "app_id", existing_type=sa.Integer(), nullable=False
        )


def downgrade() -> None:
    with op.batch_alter_table("ctl_qrcodes", schema=None) as batch_op:
        batch_op.alter_column(
            "app_id", existing_type=sa.Integer(), nullable=True
        )
