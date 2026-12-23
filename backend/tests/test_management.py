from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.timeutil import now_utc
from app.management import console as console_api
from app.management.main import app as management_app
from app.models import AuditLog, Merchant, Payment, User
from app.services.auth import hash_password
from conftest import legacy_create, login


def _csrf(me: dict) -> dict[str, str]:
    return {"X-CSRF-Token": me["csrf_token"]}


def _register(client: TestClient, email: str, merchant_name: str):
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "Register#2026",
            "display_name": "新用户",
            "merchant_name": merchant_name,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_owner_can_create_app_with_csrf_and_gateway_uses_it(management, gateway, data):
    me = login(management, data["merchant_email"], data["merchant_password"])
    assert me["active_scope"]["type"] == "merchant"
    assert "merchant:apps:manage" in me["permissions"]
    payload = {
        "name": "备用收款",
        "legacy_mid": "20002",
        "legacy_key": "brand-new-legacy-key-2026",
        "allowed_channels": ["wechat_qr"],
        "fee_bps": 30,
        "legacy_timeout_minutes": 7,
    }
    denied = management.post("/api/console/apps", json=payload)
    assert denied.status_code == 403
    assert denied.json()["code"] == "CSRF_INVALID"
    created = management.post("/api/console/apps", json=payload, headers=_csrf(me))
    assert created.status_code == 200, created.text
    result = created.json()
    assert result["app"]["legacy_mid"] == "20002"
    assert result["secrets"]["legacy_key"] == "brand-new-legacy-key-2026"
    assert result["secrets"]["v2_secret"].startswith("sk_")
    new_credentials = {
        **data,
        "legacy_mid": "20002",
        "legacy_key": "brand-new-legacy-key-2026",
    }
    created_order = legacy_create(gateway, new_credentials, "FROM-MGMT-APP")
    assert created_order.json()["code"] == 1, created_order.text
    assert created_order.json()["data"]["timeOut"] == 7


def test_registration_and_legacy_platform_role_cannot_manage_merchants(management, data):
    owner = login(management, data["merchant_email"], data["merchant_password"])
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as newcomer:
        pending_me = _register(newcomer, "new-owner@test.local", "新申请商户")
        merchant_id = pending_me["created_merchant"]["id"]
        assert pending_me["created_merchant"]["status"] == "pending"
        assert pending_me["active_scope"]["type"] == "merchant"
        assert "merchant:apps:manage" in pending_me["permissions"]
        cannot_review = management.post(
            f"/api/console/merchants/{merchant_id}/approve",
            json={"reason": "self"},
            headers=_csrf(owner),
        )
        assert cannot_review.status_code == 403
    # 旧控制面遗留的 platform_role 在商户后端不再具备任何平台权限或工作空间。
    db = SessionLocal()
    try:
        db.add(
            User(
                email="legacy-platform@test.local",
                password_hash=hash_password("Legacy@123456"),
                display_name="旧平台管理员",
                platform_role="admin",
                status="active",
            )
        )
        db.commit()
    finally:
        db.close()
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as legacy_admin:
        legacy_me = login(legacy_admin, "legacy-platform@test.local", "Legacy@123456")
        assert legacy_me["is_platform"] is False
        assert legacy_me["active_scope"]["type"] != "platform"
        assert not any(permission.startswith("platform:") for permission in legacy_me["permissions"])
        approved = legacy_admin.post(
            f"/api/console/merchants/{merchant_id}/approve",
            json={"reason": "资料完整"},
            headers=_csrf(legacy_me),
        )
        assert approved.status_code == 403
        assert legacy_admin.get("/api/console/audit").status_code == 403


def test_tenant_isolation_on_payment_detail(management, gateway, data):
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as second:
        second_me = _register(second, "second-owner@test.local", "第二商户")
        merchant_id = second_me["created_merchant"]["id"]
        db = SessionLocal()
        try:
            merchant = db.get(Merchant, merchant_id)
            merchant.status = "active"
            merchant.approved_at = now_utc()
            db.commit()
        finally:
            db.close()
        app_result = second.post(
            "/api/console/apps",
            json={
                "name": "第二应用",
                "legacy_mid": "30003",
                "legacy_key": "second-legacy-key-2026",
                "allowed_channels": ["wechat_qr"],
            },
            headers=_csrf(second_me),
        )
        assert app_result.status_code == 200, app_result.text
        other_credentials = {
            **data,
            "legacy_mid": "30003",
            "legacy_key": "second-legacy-key-2026",
        }
        created = legacy_create(gateway, other_credentials, "SECOND-TENANT-01")
        assert created.json()["code"] == 1, created.text
        order_no = created.json()["data"]["orderId"]

        db = SessionLocal()
        try:
            payment_id = db.scalar(select(Payment.id).where(Payment.order_no == order_no))
        finally:
            db.close()
        owner = login(management, data["merchant_email"], data["merchant_password"])
        forbidden_detail = management.get(f"/api/console/payments/{payment_id}")
        assert forbidden_detail.status_code == 404
        listing = management.get("/api/console/payments", params={"q": "SECOND-TENANT-01"}).json()
        assert listing["total"] == 0
        own_detail = second.get(f"/api/console/payments/{payment_id}")
        assert own_detail.status_code == 200


def test_management_refund_calls_gateway_and_scope_stats(management, gateway, data, monkeypatch):
    order = legacy_create(gateway, data, "MGMT-REFUND-01", price="10.00")
    assert order.json()["code"] == 1
    item = order.json()["data"]
    from urllib.parse import urlsplit

    path = urlsplit(item["payUrl"]).path
    gateway.post(path + "/start", data={"channel": "wechat_qr"}, follow_redirects=False)
    paid = gateway.post(path + "/simulate-success", follow_redirects=False)
    assert paid.status_code == 303

    db = SessionLocal()
    try:
        payment = db.scalar(select(Payment).where(Payment.order_no == item["orderId"]))
        payment_id = payment.id
    finally:
        db.close()
    me = login(management, data["merchant_email"], data["merchant_password"])

    def fake_gateway(method: str, path: str, payload: dict | None = None):
        response = gateway.request(
            method,
            path,
            json=payload,
            headers={"X-Service-Token": get_settings().service_token},
        )
        assert response.status_code < 400, response.text
        return response.json()

    monkeypatch.setattr(console_api, "gateway_request", fake_gateway)
    summary = management.get("/api/console/summary").json()
    assert summary["totals"]["paid_amount"] == 1000
    assert summary["totals"]["paid_count"] == 1
    detail = management.get(f"/api/console/payments/{payment_id}").json()["payment"]
    assert detail["status"] == "succeeded"
    assert detail["can_refund"] is True
    assert detail["attempts"][0]["status"] == "succeeded"

    no_csrf = management.post(
        f"/api/console/payments/{payment_id}/refunds", json={"amount": 200, "reason": "c"}
    )
    assert no_csrf.status_code == 403
    refund = management.post(
        f"/api/console/payments/{payment_id}/refunds",
        json={"amount": 200, "reason": "用户申请"},
        headers=_csrf(me),
    )
    assert refund.status_code == 200, refund.text
    assert refund.json()["refund"]["status"] == "succeeded"
    assert refund.json()["refund"]["payment_id"] == detail["payment_id"]
    detail2 = management.get(f"/api/console/payments/{payment_id}").json()["payment"]
    assert detail2["refunded_amount"] == 200
    assert management.get("/api/console/refunds").json()["total"] == 1
    assert management.get("/api/console/summary").json()["totals"]["refund_amount"] == 200
    db = SessionLocal()
    try:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "payment.refund")) is not None
    finally:
        db.close()


def test_internal_api_rejects_missing_service_token(gateway):
    response = gateway.post("/internal/v1/notifications/1/resend")
    assert response.status_code == 403
