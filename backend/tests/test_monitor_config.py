from __future__ import annotations

import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.management.main import app as management_app
from app.models import AuditLog, MerchantApp, MerchantMember, User
from app.services.auth import hash_password
from app.services.control import create_merchant
from conftest import login


def _qr_text(data_url: str) -> str:
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    assert data_url.startswith("data:image/png;base64,")
    image_bytes = base64.b64decode(data_url.split(",", 1)[1])
    image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    assert image is not None
    text, _points, _straight = cv2.QRCodeDetector().detectAndDecode(image)
    return text


def test_monitor_config_returns_matching_qr_and_string_with_audit(management, data, monkeypatch):
    monkeypatch.setattr(get_settings(), "gateway_public_url", "http://192.0.2.10:8001")
    login(management, data["merchant_email"], data["merchant_password"])

    response = management.get(f"/api/console/apps/{data['app_id']}/monitor-config")
    assert response.status_code == 200, response.text
    body = response.json()
    expected = f"192.0.2.10:8001/{data['legacy_key']}/{data['legacy_mid']}"
    assert body["gateway_host"] == "192.0.2.10:8001"
    assert body["config_string"] == expected
    assert body["legacy_mid"] == data["legacy_mid"]
    assert body["qr_data_url"].startswith("data:image/png;base64,")
    image_bytes = base64.b64decode(body["qr_data_url"].split(",", 1)[1])
    image = Image.open(io.BytesIO(image_bytes))
    assert image.format == "PNG"
    image.verify()
    assert response.headers["cache-control"] == "no-store"

    db = SessionLocal()
    try:
        audit = db.scalar(
            select(AuditLog)
            .where(AuditLog.action == "app.monitor_config.view")
            .order_by(AuditLog.id.desc())
        )
        assert audit is not None
        assert audit.target_id == data["app_public_id"]
        assert data["legacy_key"] not in (audit.detail or "")
    finally:
        db.close()


def test_monitor_config_qr_contains_exact_config_string(management, data, monkeypatch):
    monkeypatch.setattr(get_settings(), "gateway_public_url", "http://192.0.2.10:8001")
    login(management, data["merchant_email"], data["merchant_password"])
    body = management.get(
        f"/api/console/apps/{data['app_id']}/monitor-config"
    ).json()
    assert _qr_text(body["qr_data_url"]) == body["config_string"]


def test_monitor_config_is_scoped_and_requires_manage_permission(management, data, monkeypatch):
    monkeypatch.setattr(get_settings(), "gateway_public_url", "http://192.0.2.10:8001")
    login(management, data["merchant_email"], data["merchant_password"])

    db = SessionLocal()
    try:
        viewer = User(
            email="viewer-config@test.local",
            password_hash=hash_password("Viewer@123456"),
            display_name="只读成员",
            status="active",
        )
        db.add(viewer)
        db.flush()
        db.add(MerchantMember(user_id=viewer.id, merchant_id=data["merchant_id"], role="viewer"))
        db.commit()
    finally:
        db.close()
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as viewer_client:
        login(viewer_client, "viewer-config@test.local", "Viewer@123456")
        denied = viewer_client.get(f"/api/console/apps/{data['app_id']}/monitor-config")
        assert denied.status_code == 403

    db = SessionLocal()
    try:
        other = User(
            email="other-config@test.local",
            password_hash=hash_password("OtherUser@123456"),
            display_name="其他商户",
            status="active",
        )
        db.add(other)
        db.flush()
        merchant, _ = create_merchant(db, name="其他配置商户", owner_user_id=other.id)
        merchant.status = "active"
        db.commit()
    finally:
        db.close()
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as other_client:
        login(other_client, "other-config@test.local", "OtherUser@123456")
        hidden = other_client.get(f"/api/console/apps/{data['app_id']}/monitor-config")
        assert hidden.status_code == 404


def test_monitor_config_rejects_unusable_gateway_address(management, data, monkeypatch):
    login(management, data["merchant_email"], data["merchant_password"])
    for value, expected_message in (
        ("http://127.0.0.1:8001", "手机无法访问"),
        ("http://localhost:8001", "手机无法访问"),
        ("https://pay.example.com/gateway", "站点根地址"),
        ("pay.example.com", "完整的 http/https 地址"),
    ):
        monkeypatch.setattr(get_settings(), "gateway_public_url", value)
        response = management.get(f"/api/console/apps/{data['app_id']}/monitor-config")
        assert response.status_code == 409
        assert expected_message in response.json()["message"]


def test_monitor_config_requires_legacy_credentials(management, data, monkeypatch):
    monkeypatch.setattr(get_settings(), "gateway_public_url", "http://192.0.2.10:8001")
    login(management, data["merchant_email"], data["merchant_password"])
    db = SessionLocal()
    try:
        app = db.get(MerchantApp, data["app_id"])
        app.legacy_key_enc = None
        db.commit()
    finally:
        db.close()
    response = management.get(f"/api/console/apps/{data['app_id']}/monitor-config")
    assert response.status_code == 409
    assert "旧版接入号和通信密钥" in response.json()["message"]
