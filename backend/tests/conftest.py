from __future__ import annotations

import hashlib
import os
from pathlib import Path

os.environ["WM_ENV"] = "test"
_test_database_url = os.environ.get("WM_TEST_DATABASE_URL")
if _test_database_url:
    if not _test_database_url.startswith("sqlite") and not _test_database_url.split("?", 1)[0].endswith("_test"):
        raise RuntimeError("集成测试数据库名必须以 _test 结尾")
    os.environ["WM_DATABASE_URL"] = _test_database_url
else:
    os.environ["WM_DATABASE_URL"] = "sqlite:///./data/pytest_weimapay.db"
os.environ["WM_PASSWORD_ROUNDS"] = "4"
os.environ["WM_ALLOW_PRIVATE_CALLBACKS"] = "true"
os.environ["WM_GATEWAY_PUBLIC_URL"] = "http://127.0.0.1:8001"
os.environ["WM_COOKIE_SECURE"] = "false"

if not _test_database_url:
    _db_file = Path("data/pytest_weimapay.db")
    if _db_file.exists():
        _db_file.unlink()
    for suffix in ("-wal", "-shm"):
        adjacent = Path(str(_db_file) + suffix)
        if adjacent.exists():
            adjacent.unlink()

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal, engine
from app.core.timeutil import now_utc
from app.gateway.main import app as gateway_app
from app.management.main import app as management_app
from app.models import ChannelAccount, ControlBase, GatewayBase, Merchant, MerchantApp, User
from app.services.auth import hash_password
from app.services.control import create_app, create_merchant

TEST_MID = "10001"
TEST_KEY = "test-interface-secret-2026"
MERCHANT_EMAIL = "owner@test.local"
MERCHANT_PASSWORD = "Merchant@123456"


@pytest.fixture(autouse=True)
def reset_database():
    GatewayBase.metadata.drop_all(engine)
    ControlBase.metadata.drop_all(engine)
    ControlBase.metadata.create_all(engine)
    GatewayBase.metadata.create_all(engine)
    yield


@pytest.fixture
def data():
    db = SessionLocal()
    try:
        db.add_all(
            [
                ChannelAccount(
                    code="wechat_qr",
                    display_name="微信支付",
                    channel_type=1,
                    provider="test",
                    enabled=True,
                    sort_order=1,
                ),
                ChannelAccount(
                    code="alipay_qr",
                    display_name="支付宝",
                    channel_type=2,
                    provider="test",
                    enabled=True,
                    sort_order=2,
                ),
            ]
        )
        owner = User(
            email=MERCHANT_EMAIL,
            password_hash=hash_password(MERCHANT_PASSWORD),
            display_name="测试商户",
            status="active",
        )
        db.add(owner)
        db.flush()
        merchant, _ = create_merchant(
            db,
            name="测试商户",
            owner_user_id=owner.id,
            contact_email=MERCHANT_EMAIL,
        )
        merchant.status = "active"
        merchant.approved_at = now_utc()
        db.flush()
        app, secrets_out = create_app(
            db,
            merchant.id,
            {
                "name": "测试主应用",
                "mid": TEST_MID,
                "key": TEST_KEY,
                "allowed_channels": ["wechat_qr", "alipay_qr"],
                "fee_bps": 50,
                "timeout_minutes": 5,
                "default_return_url": "http://merchant.test/return",
                "allowed_domains": "merchant.test",
                "allowed_query_ips": "",
            },
        )
        db.commit()
        return {
            "owner_id": owner.id,
            "merchant_id": merchant.id,
            "app_id": app.id,
            "app_public_id": app.public_id,
            "mid": app.mid,
            "key": TEST_KEY,
            "merchant_email": MERCHANT_EMAIL,
            "merchant_password": MERCHANT_PASSWORD,
        }
    finally:
        db.close()


@pytest.fixture
def gateway():
    with TestClient(gateway_app, base_url="http://127.0.0.1:8001") as client:
        yield client


@pytest.fixture
def management():
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as client:
        yield client


def sign_params(mid: str, pay_id: str, param: str, typ: str, price: str, key: str) -> str:
    return hashlib.md5((mid + pay_id + param + typ + price + key).encode("utf-8")).hexdigest()


def create_order(
    client: TestClient,
    data: dict,
    pay_id: str,
    *,
    price: str = "1.00",
    typ: str = "1",
    param: str = "test-param",
    notify_url: str = "",
    return_url: str = "",
):
    sign = sign_params(data["mid"], pay_id, param, typ, price, data["key"])
    params = {
        "mid": data["mid"],
        "payId": pay_id,
        "param": param,
        "type": typ,
        "price": price,
        "sign": sign,
    }
    if notify_url:
        params["notifyUrl"] = notify_url
    if return_url:
        params["returnUrl"] = return_url
    return client.get("/createOrder", params=params)


def login(client: TestClient, email: str, password: str):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()
