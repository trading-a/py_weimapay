from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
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

LEGACY_MID = "10001"
LEGACY_KEY = "test-legacy-secret-2026"
V2_SECRET = "test-v2-secret-2026"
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
                    legacy_type=1,
                    provider="test",
                    enabled=True,
                    sort_order=1,
                ),
                ChannelAccount(
                    code="alipay_qr",
                    display_name="支付宝",
                    legacy_type=2,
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
                "legacy_mid": LEGACY_MID,
                "legacy_key": LEGACY_KEY,
                "allowed_channels": ["wechat_qr", "alipay_qr"],
                "fee_bps": 50,
                "legacy_timeout_minutes": 5,
                "default_return_url": "http://merchant.test/return",
                "allowed_domains": "merchant.test",
                "allowed_query_ips": "",
            },
        )
        from app.core.crypto import encrypt_secret
        from app.services.control import publish_app

        app.v2_secret_enc = encrypt_secret(V2_SECRET)
        publish_app(db, app)
        db.commit()
        return {
            "owner_id": owner.id,
            "merchant_id": merchant.id,
            "app_id": app.id,
            "app_public_id": app.public_id,
            "legacy_mid": app.legacy_mid,
            "legacy_key": LEGACY_KEY,
            "v2_key_id": app.v2_key_id,
            "v2_secret": V2_SECRET,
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


def legacy_sign(mid: str, pay_id: str, param: str, typ: str, price: str, key: str) -> str:
    return hashlib.md5((mid + pay_id + param + typ + price + key).encode("utf-8")).hexdigest()


def legacy_create(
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
    sign = legacy_sign(data["legacy_mid"], pay_id, param, typ, price, data["legacy_key"])
    params = {
        "mid": data["legacy_mid"],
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


def v2_headers(
    data: dict,
    method: str,
    path: str,
    body: bytes = b"",
    *,
    timestamp: int | None = None,
    nonce: str | None = None,
) -> dict[str, str]:
    ts = str(timestamp if timestamp is not None else int(time.time()))
    n = nonce or secrets.token_urlsafe(18)
    digest = hashlib.sha256(body).hexdigest()
    signing = "\n".join([method.upper(), path, "", ts, n, digest])
    signature = hmac.new(
        data["v2_secret"].encode("utf-8"), signing.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return {
        "X-Key-Id": data["v2_key_id"],
        "X-Timestamp": ts,
        "X-Nonce": n,
        "X-Signature": signature,
        "Content-Type": "application/json",
    }


def login(client: TestClient, email: str, password: str):
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()
