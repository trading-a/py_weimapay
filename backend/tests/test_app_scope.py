from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.core.timeutil import now_utc
from app.management.main import app as management_app
from app.models import (
    AppPublication,
    AppPushLog,
    MerchantApp,
    MerchantMember,
    Payment,
    Refund,
    User,
)
from app.services.auth import hash_password
from app.services.control import create_app, create_merchant
from app.services.payments import (
    confirm_payment,
    create_payment,
    create_refund,
    start_attempt,
)
from conftest import login


def _paid(db, app: MerchantApp, order_no: str, amount: int, *, notify: bool = False) -> Payment:
    publication = db.get(AppPublication, app.id)
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description="scope",
        api_mode="v2",
        channel="wechat_qr",
        notify_url="http://merchant.test/notify" if notify else "",
    )
    attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
    payment = confirm_payment(
        db,
        payment,
        provider_transaction_id="scope-" + order_no,
        amount=amount,
        currency="CNY",
        attempt_public_id=attempt.public_id,
    )
    db.commit()
    return payment


def _refund_succeeded(db, payment: Payment, amount: int):
    refund = create_refund(db, payment, amount=amount, reason="scope")
    refund.status = "succeeded"
    refund.completed_at = now_utc()
    db.commit()
    return refund


def _second_app(db, merchant_id: int) -> MerchantApp:
    app, _ = create_app(
        db,
        merchant_id,
        {
            "name": "应用二",
            "allowed_channels": ["wechat_qr"],
            "allowed_domains": "merchant.test",
            "fee_bps": 20,
        },
    )
    db.commit()
    return app


def _finance_user(db, merchant_id: int) -> None:
    user = User(
        email="finance-scope@test.local",
        password_hash=hash_password("Finance@123456"),
        display_name="财务",
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(MerchantMember(user_id=user.id, merchant_id=merchant_id, role="finance"))
    db.commit()


def test_merchant_app_scope_filters_all_operating_views(management, data, monkeypatch):
    db = SessionLocal()
    try:
        app1 = db.get(MerchantApp, data["app_id"])
        app2 = _second_app(db, data["merchant_id"])
        app2_public = app2.public_id
        first = _paid(db, app1, "SCOPE-APP1", 1000, notify=True)
        second = _paid(db, app2, "SCOPE-APP2", 2000, notify=True)
        _refund_succeeded(db, first, 100)
        _refund_succeeded(db, second, 300)
        db.add_all(
            [
                AppPushLog(
                    mid="scope-app1",
                    outcome="accepted",
                    success=True,
                    response_code=1,
                    message="ok",
                    merchant_id=data["merchant_id"],
                    app_id=app1.id,
                    payment_id=first.id,
                ),
                AppPushLog(
                    mid="scope-app2",
                    outcome="accepted",
                    success=True,
                    response_code=1,
                    message="ok",
                    merchant_id=data["merchant_id"],
                    app_id=app2.id,
                    payment_id=second.id,
                ),
                AppPushLog(
                    mid="scope-unknown",
                    outcome="signature_invalid",
                    success=False,
                    response_code=-1,
                    message="bad sign",
                    merchant_id=data["merchant_id"],
                ),
            ]
        )
        db.commit()
        other = User(
            email="other-scope@test.local",
            password_hash=hash_password("Other@123456"),
            display_name="另一商户",
            status="active",
        )
        db.add(other)
        db.flush()
        merchant, _ = create_merchant(db, name="另一经营商户", owner_user_id=other.id)
        merchant.status = "active"
        other_app, _ = create_app(
            db,
            merchant.id,
            {"name": "别家的应用", "allowed_channels": ["wechat_qr"]},
        )
        db.commit()
        other_public = other_app.public_id
    finally:
        db.close()

    login(management, data["merchant_email"], data["merchant_password"])

    options = management.get("/api/console/app-options")
    assert options.status_code == 200
    assert {item["public_id"] for item in options.json()["items"]} == {
        data["app_public_id"],
        app2_public,
    }

    all_stats = management.get("/api/console/statistics", params={"days": 30}).json()
    assert all_stats["totals"]["paid_amount"] == 3000
    assert all_stats["totals"]["refund_amount"] == 400
    assert all_stats["totals"]["created_count"] == 2
    scoped = management.get(
        "/api/console/statistics",
        params={"days": 30, "app_public_id": app2_public},
    ).json()
    assert scoped["totals"]["paid_amount"] == 2000
    assert scoped["totals"]["refund_amount"] == 300
    assert scoped["totals"]["created_count"] == 1
    assert scoped["range"]["app_id"] == app2.id
    assert [item["app_public_id"] for item in scoped["apps"]] == [app2_public]

    summary = management.get(
        "/api/console/summary", params={"app_public_id": app2_public}
    ).json()
    assert summary["totals"]["paid_amount"] == 2000
    assert {item["app_public_id"] for item in summary["recent_payments"]} == {app2_public}

    payments = management.get(
        "/api/console/payments", params={"app_public_id": app2_public}
    ).json()
    assert payments["total"] == 1
    assert payments["items"][0]["merchant_order_no"] == "SCOPE-APP2"
    refunds = management.get(
        "/api/console/refunds", params={"app_public_id": app2_public}
    ).json()
    assert refunds["total"] == 1
    assert refunds["items"][0]["app_public_id"] == app2_public
    assert refunds["items"][0]["app_name"] == "应用二"

    notifications = management.get(
        "/api/console/notifications", params={"app_public_id": app2_public}
    ).json()
    assert notifications["total"] >= 1
    assert all(item["app_public_id"] == app2_public for item in notifications["items"])
    assert all(item["app_name"] == "应用二" for item in notifications["items"])

    pushes = management.get(
        "/api/console/app-push", params={"app_public_id": app2_public}
    ).json()
    assert pushes["total"] == 1
    assert pushes["items"][0]["mid"] == "scope-app2"
    assert pushes["items"][0]["app_public_id"] == app2_public
    push_summary = management.get(
        "/api/console/app-push/summary", params={"app_public_id": app2_public}
    ).json()
    assert push_summary["total"] == 1
    assert push_summary["accepted"] == 1
    all_pushes = management.get("/api/console/app-push").json()
    assert all_pushes["total"] == 3
    assert any(item["app_name"] == "未识别应用" for item in all_pushes["items"])

    mismatch = management.get(
        "/api/console/app-push",
        params={"app_public_id": app1.public_id, "app_id": app2.id},
    )
    assert mismatch.status_code == 400
    assert management.get(
        "/api/console/payments", params={"app_public_id": other_public}
    ).status_code == 404
    assert management.get(
        "/api/console/statistics", params={"app_public_id": other_public}
    ).status_code == 404

    with SessionLocal() as db:
        _finance_user(db, data["merchant_id"])
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as finance_client:
        login(finance_client, "finance-scope@test.local", "Finance@123456")
        assert finance_client.get("/api/console/app-options").status_code == 200
        assert finance_client.get("/api/console/apps").status_code == 403
        response = finance_client.get(
            "/api/console/payments", params={"app_public_id": app2_public}
        )
        assert response.status_code == 200
        assert response.json()["total"] == 1
