"""add merchant wallets and recharge settings

Revision ID: f3c4d5e6f7a8
Revises: e4c9a1f2b3d4
Create Date: 2026-12-26 14:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.crypto import encrypt_secret, generate_key, generate_mid
from app.core.timeutil import now_utc
from app.services.auth import generate_password, hash_password


revision: str = "f3c4d5e6f7a8"
down_revision: Union[str, None] = "e4c9a1f2b3d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLLECTOR_EMAIL = "platform-recharge@system.local"


def _insert_preset_collector(bind) -> None:
    existing = bind.execute(
        sa.text("SELECT id FROM ctl_users WHERE email = :email"),
        {"email": COLLECTOR_EMAIL},
    ).scalar_one_or_none()
    if existing is not None:
        print(
            f"预置平台收款商户已跳过：账号 {COLLECTOR_EMAIL} 已存在，"
            "请在平台后台充值设置中手动选择收款商户和应用。"
        )
        return

    now = now_utc()
    bind.execute(
        sa.text(
            "INSERT INTO ctl_users (email, password_hash, display_name, platform_role, "
            "status, last_login_at, created_at, updated_at) VALUES (:email, :password_hash, "
            ":display_name, NULL, 'active', NULL, :created_at, :updated_at)"
        ),
        {
            "email": COLLECTOR_EMAIL,
            "password_hash": hash_password(generate_password()),
            "display_name": "平台充值收款",
            "created_at": now,
            "updated_at": now,
        },
    )
    user_id = bind.execute(
        sa.text("SELECT id FROM ctl_users WHERE email = :email"),
        {"email": COLLECTOR_EMAIL},
    ).scalar_one()

    merchant_public_id = f"mch_{generate_key()[:16]}"
    bind.execute(
        sa.text(
            "INSERT INTO ctl_merchants (public_id, name, contact_name, contact_email, "
            "contact_phone, remark, status, review_reason, approved_at, owner_user_id, "
            "initial_gift_state, created_at, updated_at) VALUES (:public_id, :name, "
            ":contact_name, :contact_email, '', :remark, 'active', :review_reason, :approved_at, "
            ":owner_user_id, 'none', :created_at, :updated_at)"
        ),
        {
            "public_id": merchant_public_id,
            "name": "平台充值收款商户",
            "contact_name": "平台充值收款",
            "contact_email": COLLECTOR_EMAIL,
            "remark": "平台在线充值专用收款商户",
            "review_reason": "平台预置收款商户",
            "approved_at": now,
            "owner_user_id": user_id,
            "created_at": now,
            "updated_at": now,
        },
    )
    merchant_id = bind.execute(
        sa.text("SELECT id FROM ctl_merchants WHERE public_id = :public_id"),
        {"public_id": merchant_public_id},
    ).scalar_one()

    mid = generate_mid()
    while bind.execute(
        sa.text("SELECT id FROM ctl_apps WHERE mid = :mid"), {"mid": mid}
    ).scalar_one_or_none() is not None:
        mid = generate_mid()
    channels = bind.execute(
        sa.text("SELECT code FROM ctl_channels WHERE enabled ORDER BY sort_order, id")
    ).scalars().all()
    app_public_id = f"app_{generate_key()[:16]}"
    bind.execute(
        sa.text(
            "INSERT INTO ctl_apps (public_id, merchant_id, name, status, mid, key_enc, "
            "default_notify_url, default_return_url, allowed_domains, allowed_query_ips, "
            "allowed_channels, fee_bps, timeout_minutes, created_at, updated_at) "
            "VALUES (:public_id, :merchant_id, :name, 'active', :mid, :key_enc, '', '', '', '', "
            ":allowed_channels, 0, 15, :created_at, :updated_at)"
        ),
        {
            "public_id": app_public_id,
            "merchant_id": merchant_id,
            "name": "平台充值收款应用",
            "mid": mid,
            "key_enc": encrypt_secret(generate_key()),
            "allowed_channels": ",".join(channels),
            "created_at": now,
            "updated_at": now,
        },
    )
    app_id = bind.execute(
        sa.text("SELECT id FROM ctl_apps WHERE public_id = :public_id"),
        {"public_id": app_public_id},
    ).scalar_one()

    bind.execute(
        sa.text(
            "INSERT INTO ctl_recharge_settings (enabled, collector_merchant_id, collector_app_id, "
            "preset_amounts, custom_amount_enabled, min_amount, max_amount, "
            "updated_by_admin_id, updated_by_name, created_at, updated_at) VALUES "
            "(false, :merchant_id, :app_id, :preset_amounts, true, 100, 1000000, NULL, "
            "'系统预置', :created_at, :updated_at)"
        ),
        {
            "merchant_id": merchant_id,
            "app_id": app_id,
            "preset_amounts": "[5000,10000,50000,100000]",
            "created_at": now,
            "updated_at": now,
        },
    )
    print(
        f"已预置平台收款商户：{merchant_public_id}，应用：{app_public_id}，"
        "在线充值默认关闭。"
    )


def upgrade() -> None:
    with op.batch_alter_table("ctl_merchants") as batch_op:
        batch_op.add_column(
            sa.Column(
                "initial_gift_state",
                sa.String(length=16),
                nullable=False,
                server_default="none",
            )
        )
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE ctl_merchants SET initial_gift_state = "
            "CASE WHEN status = 'pending' THEN 'pending' ELSE 'none' END"
        )
    )

    op.create_table(
        "ctl_recharge_settings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("collector_merchant_id", sa.Integer(), nullable=True),
        sa.Column("collector_app_id", sa.Integer(), nullable=True),
        sa.Column(
            "preset_amounts",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "custom_amount_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column("min_amount", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("max_amount", sa.Integer(), nullable=False, server_default="1000000"),
        sa.Column("updated_by_admin_id", sa.Integer(), nullable=True),
        sa.Column("updated_by_name", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    _insert_preset_collector(bind)


def downgrade() -> None:
    op.drop_table("ctl_recharge_settings")
    with op.batch_alter_table("ctl_merchants") as batch_op:
        batch_op.drop_column("initial_gift_state")
