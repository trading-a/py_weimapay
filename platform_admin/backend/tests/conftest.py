from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in os.sys.path:
    os.sys.path.insert(0, str(BACKEND_DIR))

os.environ["ADMIN_DATABASE__URL"] = "sqlite:///./data/platform_admin_split_test.db"
os.environ["ADMIN_DATABASE__TABLE_PREFIX"] = "pa_"
os.environ["WM_ENV"] = "test"
_test_business_url = os.environ.get("WM_TEST_DATABASE_URL")
if _test_business_url:
    if (
        not _test_business_url.startswith("sqlite")
        and not _test_business_url.split("?", 1)[0].endswith("_test")
    ):
        raise RuntimeError("集成测试业务数据库名必须以 _test 结尾")
    os.environ["WM_DATABASE_URL"] = _test_business_url
else:
    os.environ["WM_DATABASE_URL"] = "sqlite:///./data/payment_business_split_test.db"
os.environ["WM_PASSWORD_ROUNDS"] = "4"
os.environ.setdefault("WM_ALLOW_PRIVATE_CALLBACKS", "true")

_database_files = ["platform_admin_split_test.db"]
if not _test_business_url:
    _database_files.append("payment_business_split_test.db")
for _name in _database_files:
    for _suffix in ("", "-wal", "-shm"):
        _file = BACKEND_DIR / "data" / (_name + _suffix)
        if _file.exists():
            _file.unlink()

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from admin_framework.core.security import hash_password as admin_hash_password
from admin_framework.db.base import Base as AdminBase
from admin_framework.db.session import SessionLocal as AdminSession
from admin_framework.db.session import engine as admin_engine
from admin_framework.models.role import Role
from admin_framework.models.user import User as AdminUser
from admin_framework.services.seed import seed_all

import main as admin_main
from app.core.db import SessionLocal as BusinessSession
from app.core.db import engine as business_engine
from app.core.timeutil import now_utc
from app.management.main import app as merchant_app
from app.models import ChannelAccount, Merchant, MerchantMember, User, create_all_models
from app.services.auth import hash_password


@pytest.fixture(scope="module")
def env():
    AdminBase.metadata.create_all(admin_engine)
    from app.models import ControlBase, GatewayBase

    create_all_models(business_engine)
    with AdminSession() as db:
        seed_all(db)
        user = db.scalar(select(AdminUser).where(AdminUser.username == "admin"))
        user.username = "admin@weimapay.local"
        user.email = "admin@weimapay.local"
        user.password = admin_hash_password("Admin@123456")
        db.commit()
    with BusinessSession() as db:
        db.add_all(
            [
                ChannelAccount(code="wechat_qr", display_name="微信支付", channel_type=1, provider="test", enabled=True, sort_order=1),
                ChannelAccount(code="alipay_qr", display_name="支付宝", channel_type=2, provider="test", enabled=True, sort_order=2),
            ]
        )
        marker = User(
            email="admin@weimapay.local", password_hash=hash_password("Admin@123456"),
            display_name="平台管理员", platform_role="admin", status="active",
        )
        merchant_owner = User(
            email="owner@split.test", password_hash=hash_password("Owner@123456"),
            display_name="商户", status="active",
        )
        db.add_all([marker, merchant_owner])
        db.flush()
        pending = Merchant(
            public_id="mch_split_pending", name="拆分测试商户", contact_name="商户",
            contact_email="owner@split.test", status="pending", approved_at=None,
        )
        db.add(pending)
        db.flush()
        db.add(MerchantMember(user_id=merchant_owner.id, merchant_id=pending.id, role="owner"))
        db.commit()
    return {"merchant_id": pending.id, "marker_email": "admin@weimapay.local"}


@pytest.fixture
def admin_client(env):
    with TestClient(admin_main.app, base_url="http://127.0.0.1:8100") as client:
        yield client


@pytest.fixture
def merchant_client(env):
    with TestClient(merchant_app, base_url="http://127.0.0.1:8000") as client:
        yield client
