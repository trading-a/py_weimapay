from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal
from app.management.main import app as management_app
from app.models import AuditLog, MerchantMember, User
from app.services.auth import hash_password
from app.services.control import create_merchant
from conftest import legacy_sign, login


def test_credentials_can_be_viewed_any_time_with_audit(management, data):
    me = login(management, data["merchant_email"], data["merchant_password"])
    response = management.get(f"/api/console/apps/{data['app_id']}/credentials")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["legacy_mid"] == data["legacy_mid"]
    assert body["legacy_key"] == data["legacy_key"]
    assert body["v2_key_id"] == data["v2_key_id"]
    assert body["v2_secret"] == data["v2_secret"]
    assert response.headers["cache-control"] == "no-store"

    with SessionLocal() as db:
        audit = db.scalar(
            select(AuditLog)
            .where(AuditLog.action == "app.credentials.view")
            .order_by(AuditLog.id.desc())
        )
        assert audit is not None
        assert audit.target_id == data["app_public_id"]
        assert data["legacy_key"] not in (audit.detail or "")
        assert data["v2_secret"] not in (audit.detail or "")
    assert me["csrf_token"]


def test_credentials_are_scoped_and_require_app_manage_permission(management, data):
    login(management, data["merchant_email"], data["merchant_password"])
    with SessionLocal() as db:
        viewer = User(
            email="viewer-credentials@test.local",
            password_hash=hash_password("Viewer@123456"),
            display_name="只读成员",
            status="active",
        )
        db.add(viewer)
        db.flush()
        db.add(MerchantMember(user_id=viewer.id, merchant_id=data["merchant_id"], role="viewer"))
        db.commit()
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as viewer_client:
        login(viewer_client, "viewer-credentials@test.local", "Viewer@123456")
        assert viewer_client.get(
            f"/api/console/apps/{data['app_id']}/credentials"
        ).status_code == 403

    with SessionLocal() as db:
        other = User(
            email="other-credentials@test.local",
            password_hash=hash_password("OtherUser@123456"),
            display_name="其他商户",
            status="active",
        )
        db.add(other)
        db.flush()
        merchant, _ = create_merchant(db, name="其他凭据商户", owner_user_id=other.id)
        merchant.status = "active"
        db.commit()
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as other_client:
        login(other_client, "other-credentials@test.local", "OtherUser@123456")
        assert other_client.get(
            f"/api/console/apps/{data['app_id']}/credentials"
        ).status_code == 404


def test_rotate_legacy_secret_invalidates_old_key_and_updates_monitor_config(
    management, gateway, data, monkeypatch
):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "gateway_public_url", "http://192.0.2.10:8001")
    me = login(management, data["merchant_email"], data["merchant_password"])
    old_key = data["legacy_key"]
    response = management.post(
        f"/api/console/apps/{data['app_id']}/rotate-legacy-secret",
        headers={"X-CSRF-Token": me["csrf_token"]},
    )
    assert response.status_code == 200, response.text
    new_key = response.json()["legacy_key"]
    assert new_key and new_key != old_key

    credentials = management.get(
        f"/api/console/apps/{data['app_id']}/credentials"
    ).json()
    assert credentials["legacy_key"] == new_key
    config = management.get(
        f"/api/console/apps/{data['app_id']}/monitor-config"
    ).json()["config_string"]
    assert config.endswith(f"/{new_key}/{data['legacy_mid']}")

    def create(sign: str, pay_id: str):
        return gateway.get(
            "/createOrder",
            params={
                "mid": data["legacy_mid"],
                "payId": pay_id,
                "param": "rotate-check",
                "type": "1",
                "price": "1.00",
                "sign": sign,
            },
        )

    old_result = create(
        legacy_sign(data["legacy_mid"], "ROTATE-OLD", "rotate-check", "1", "1.00", old_key),
        "ROTATE-OLD",
    )
    assert old_result.json()["code"] == -1
    assert "签名" in old_result.json()["msg"]
    new_result = create(
        legacy_sign(data["legacy_mid"], "ROTATE-NEW", "rotate-check", "1", "1.00", new_key),
        "ROTATE-NEW",
    )
    assert new_result.json()["code"] == 1, new_result.text

    with SessionLocal() as db:
        actions = list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))
        assert "app.rotate_legacy_secret" in actions


def test_rotate_v1_secret_is_visible_again(management, data):
    me = login(management, data["merchant_email"], data["merchant_password"])
    before = management.get(f"/api/console/apps/{data['app_id']}/credentials").json()
    response = management.post(
        f"/api/console/apps/{data['app_id']}/rotate-v2-secret",
        headers={"X-CSRF-Token": me["csrf_token"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["secret"] != before["v2_secret"]
    assert response.json()["key_id"] != before["v2_key_id"]

    after = management.get(f"/api/console/apps/{data['app_id']}/credentials").json()
    assert after["v2_secret"] == response.json()["secret"]
    assert after["v2_key_id"] == response.json()["key_id"]
