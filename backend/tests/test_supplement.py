from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.management import console as console_api
from app.management.main import app as management_app
from app.models import (
    AuditLog,
    ManualCompletion,
    MerchantApp,
    NotificationAttempt,
    NotificationJob,
    Payment,
)
from app.services.control import update_app
from app.services.notifications import run_worker_once
from app.services.payments import confirm_payment, fee_for
from conftest import create_order, login


class CallbackHandler(BaseHTTPRequestHandler):
    paths: list[str] = []
    hook = None

    def do_GET(self):  # noqa: N802
        CallbackHandler.paths.append(self.path)
        hook = CallbackHandler.hook
        if hook is not None:
            CallbackHandler.hook = None
            hook(self.path)
        if self.path.startswith("/ok"):
            status, body = 200, b"success\n"
        elif self.path.startswith("/err"):
            status, body = 500, b"server error"
        else:
            status, body = 200, b"ok"
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):  # noqa: D401
        return


@pytest.fixture
def callback_server():
    CallbackHandler.paths = []
    CallbackHandler.hook = None
    server = ThreadingHTTPServer(("127.0.0.1", 0), CallbackHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", CallbackHandler.paths
    finally:
        server.shutdown()
        server.server_close()


def _set_notify(data, url):
    db = SessionLocal()
    try:
        app = db.get(MerchantApp, data["app_id"])
        update_app(
            db,
            app,
            {
                "allowed_domains": "127.0.0.1",
                "default_notify_url": url,
            },
        )
        db.commit()
    finally:
        db.close()


def _csrf(me: dict) -> dict[str, str]:
    return {"X-CSRF-Token": me["csrf_token"]}


def _patch_gateway(monkeypatch, gateway):
    def fake_gateway(method: str, path: str, payload: dict | None = None, *, timeout: float = 5.0):
        response = gateway.request(
            method,
            path,
            json=payload,
            headers={"X-Service-Token": get_settings().service_token},
        )
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400:
            detail = body.get("detail") or body.get("message") or "网关操作失败"
            raise AppError(
                response.status_code if response.status_code < 500 else 502,
                "GATEWAY_OPERATION_FAILED",
                str(detail),
            )
        return body

    monkeypatch.setattr(console_api, "gateway_request", fake_gateway)


def _payment_id(order_no: str) -> int:
    db = SessionLocal()
    try:
        payment_id = db.scalar(select(Payment.id).where(Payment.order_no == order_no))
        assert payment_id is not None
        return int(payment_id)
    finally:
        db.close()


def test_supplement_success_confirms_payment_and_records_everything(
    management, gateway, data, callback_server, monkeypatch
):
    base_url, paths = callback_server
    _set_notify(data, base_url + "/ok")
    _patch_gateway(monkeypatch, gateway)
    created = create_order(gateway, data, "SUP-OK-0001", price="1.00")
    assert created.json()["code"] == 1, created.text
    item = created.json()["data"]
    payment_id = _payment_id(item["orderId"])

    me = login(management, data["merchant_email"], data["merchant_password"])
    detail = management.get(f"/api/console/payments/{payment_id}").json()["payment"]
    assert detail["status"] == "requires_action"
    assert detail["can_supplement"] is True

    response = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "用户已付款但监控端未上报，已核对到账记录", "evidence_no": "WX202612260001"},
        headers=_csrf(me),
    )
    assert response.status_code == 200, response.text
    assert response.json()["payment"]["status"] == "succeeded"
    assert len(paths) == 1

    db = SessionLocal()
    try:
        payment = db.get(Payment, payment_id)
        assert payment.status == "succeeded"
        assert payment.fee_amount == fee_for(100, 50)
        assert payment.notify_acknowledged is True
        assert payment.paid_at is not None
        job = db.scalar(select(NotificationJob).where(NotificationJob.payment_id == payment_id))
        assert job is not None
        assert job.status == "delivered"
        assert job.attempts == 1
        assert job.delivered_at is not None
        assert job.last_http_status == 200
        attempt = db.scalar(
            select(NotificationAttempt).where(NotificationAttempt.job_id == job.id)
        )
        assert attempt is not None
        assert attempt.success is True
        assert attempt.attempt_no == 1
        assert attempt.response_body.strip() == "success"
        completion = db.scalar(
            select(ManualCompletion).where(ManualCompletion.payment_id == payment_id)
        )
        assert completion is not None
        assert completion.outcome == "succeeded"
        assert completion.previous_status == "requires_action"
        assert completion.reason == "用户已付款但监控端未上报，已核对到账记录"
        assert completion.evidence_no == "WX202612260001"
        assert completion.operator_user_id == data["owner_id"]
        assert completion.operator_email == data["merchant_email"]
        assert completion.notification_job_id == job.id
        assert completion.response_status == 200
        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.action == "payment.supplement",
                AuditLog.target_id == payment.public_id,
            )
        )
        assert audit is not None
        assert audit.actor_user_id == data["owner_id"]
        assert audit.merchant_id == data["merchant_id"]
        assert "WX202612260001" in audit.detail
    finally:
        db.close()

    state = gateway.get("/pay/getOrder", params={"orderId": item["orderId"]}).json()
    assert state["data"]["state"] == 1
    # 同步通知已记录为已送达，worker 不会再次投递。
    db = SessionLocal()
    try:
        assert run_worker_once(db) == 0
    finally:
        db.close()
    assert len(paths) == 1


def test_supplement_notification_failure_keeps_payment_status(
    management, gateway, data, callback_server, monkeypatch
):
    base_url, paths = callback_server
    _set_notify(data, base_url + "/bad")
    _patch_gateway(monkeypatch, gateway)
    created = create_order(gateway, data, "SUP-BAD-0001", price="1.00")
    assert created.json()["code"] == 1, created.text
    payment_id = _payment_id(created.json()["data"]["orderId"])
    me = login(management, data["merchant_email"], data["merchant_password"])

    response = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "测试通知失败"},
        headers=_csrf(me),
    )
    assert response.status_code == 409, response.text
    assert "商户通知失败，支付状态未变更" in response.text

    db = SessionLocal()
    try:
        payment = db.get(Payment, payment_id)
        assert payment.status == "requires_action"
        assert payment.paid_at is None
        assert payment.notify_acknowledged is False
        assert db.scalar(select(NotificationJob).where(NotificationJob.payment_id == payment_id)) is None
        completion = db.scalar(
            select(ManualCompletion).where(ManualCompletion.payment_id == payment_id)
        )
        assert completion is not None
        assert completion.outcome == "notification_failed"
        assert completion.evidence_no == ""
        assert completion.response_status == 200
        assert completion.error_message == "商户未返回 success"
    finally:
        db.close()
    assert len(paths) == 1

    # HTTP 500 同样不改变订单状态。
    _set_notify(data, base_url + "/err")
    created2 = create_order(gateway, data, "SUP-ERR-0001", price="1.00")
    assert created2.json()["code"] == 1, created2.text
    payment_id2 = _payment_id(created2.json()["data"]["orderId"])
    failed = management.post(
        f"/api/console/payments/{payment_id2}/supplement",
        json={"reason": "测试 HTTP 500"},
        headers=_csrf(me),
    )
    assert failed.status_code == 409
    db = SessionLocal()
    try:
        payment2 = db.get(Payment, payment_id2)
        assert payment2.status == "requires_action"
        completion2 = db.scalar(
            select(ManualCompletion).where(ManualCompletion.payment_id == payment_id2)
        )
        assert completion2 is not None
        assert completion2.outcome == "notification_failed"
        assert completion2.response_status == 500
    finally:
        db.close()


def test_supplement_state_validation_expired_and_missing_notify(
    management, gateway, data, callback_server, monkeypatch
):
    base_url, _ = callback_server
    _patch_gateway(monkeypatch, gateway)
    me = login(management, data["merchant_email"], data["merchant_password"])

    _set_notify(data, base_url + "/ok")
    created = create_order(gateway, data, "SUP-EXP-0001", price="1.00")
    assert created.json()["code"] == 1, created.text
    payment_id = _payment_id(created.json()["data"]["orderId"])
    db = SessionLocal()
    try:
        payment = db.get(Payment, payment_id)
        payment.status = "expired"
        payment.finalized_at = payment.expires_at
        db.commit()
    finally:
        db.close()
    detail = management.get(f"/api/console/payments/{payment_id}").json()["payment"]
    assert detail["can_supplement"] is True
    ok = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "超时后核对到账"},
        headers=_csrf(me),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["payment"]["status"] == "succeeded"

    # 已成功订单不能再次补单。
    duplicate = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "重复补单"},
        headers=_csrf(me),
    )
    assert duplicate.status_code == 409
    assert "订单已成功，无需补单" in duplicate.text
    detail2 = management.get(f"/api/console/payments/{payment_id}").json()["payment"]
    assert detail2["can_supplement"] is False

    # failed / canceled 不允许补单。
    for status_value in ("failed", "canceled"):
        created = create_order(gateway, data, f"SUP-{status_value.upper()}-1", price="1.00")
        assert created.json()["code"] == 1, created.text
        pid = _payment_id(created.json()["data"]["orderId"])
        db = SessionLocal()
        try:
            payment = db.get(Payment, pid)
            payment.status = status_value
            db.commit()
        finally:
            db.close()
        rejected = management.post(
            f"/api/console/payments/{pid}/supplement",
            json={"reason": "测试终态"},
            headers=_csrf(me),
        )
        assert rejected.status_code == 409
        assert "当前支付状态不允许补单" in rejected.text

    # 没有通知地址的订单不能补单。
    db = SessionLocal()
    try:
        app = db.get(MerchantApp, data["app_id"])
        update_app(db, app, {"allowed_domains": "merchant.test", "default_notify_url": ""})
        db.commit()
    finally:
        db.close()
    no_notify = create_order(gateway, data, "SUP-NONOTIFY-1", price="1.00")
    assert no_notify.json()["code"] == 1, no_notify.text
    pid = _payment_id(no_notify.json()["data"]["orderId"])
    detail3 = management.get(f"/api/console/payments/{pid}").json()["payment"]
    assert detail3["can_supplement"] is False
    rejected = management.post(
        f"/api/console/payments/{pid}/supplement",
        json={"reason": "无通知地址"},
        headers=_csrf(me),
    )
    assert rejected.status_code == 409
    assert "未配置通知地址" in rejected.text


def test_supplement_validation_csrf_and_scope(
    management, gateway, data, callback_server, monkeypatch
):
    base_url, _ = callback_server
    _set_notify(data, base_url + "/ok")
    _patch_gateway(monkeypatch, gateway)
    created = create_order(gateway, data, "SUP-SCOPE-0001", price="1.00")
    assert created.json()["code"] == 1, created.text
    payment_id = _payment_id(created.json()["data"]["orderId"])
    me = login(management, data["merchant_email"], data["merchant_password"])

    no_csrf = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "缺少令牌"},
    )
    assert no_csrf.status_code == 403
    empty_reason = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "   "},
        headers=_csrf(me),
    )
    assert empty_reason.status_code == 400
    long_reason = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "x" * 301},
        headers=_csrf(me),
    )
    assert long_reason.status_code == 400
    long_evidence = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "原因", "evidence_no": "x" * 121},
        headers=_csrf(me),
    )
    assert long_evidence.status_code == 400

    # 另一商户无法补单当前商户的订单。
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as second:
        registered = second.post(
            "/api/auth/register",
            json={
                "email": "supplement-second@test.local",
                "password": "Register#2026",
                "display_name": "第二商户",
                "merchant_name": "第二商户",
            },
        )
        assert registered.status_code == 200, registered.text
        second_me = registered.json()
        other = second.post(
            f"/api/console/payments/{payment_id}/supplement",
            json={"reason": "越权补单"},
            headers={"X-CSRF-Token": second_me["csrf_token"]},
        )
        assert other.status_code == 404

    # 未进入商户工作空间（patron）不能补单。
    switched = management.post(
        "/api/auth/switch-scope",
        json={"type": "patron"},
        headers=_csrf(me),
    )
    assert switched.status_code == 200, switched.text
    patron_me = switched.json()
    patron = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "patron 补单"},
        headers={"X-CSRF-Token": patron_me["csrf_token"]},
    )
    assert patron.status_code == 403

    # 同一账号切换到自己的另一商户后，不能补单原商户订单。
    back = management.post(
        "/api/auth/switch-scope",
        json={"type": "merchant", "merchant_id": data["merchant_id"]},
        headers={"X-CSRF-Token": patron_me["csrf_token"]},
    )
    assert back.status_code == 200, back.text
    back_me = back.json()
    second_merchant = management.post(
        "/api/console/merchants",
        json={"name": "同账号第二商户"},
        headers={"X-CSRF-Token": back_me["csrf_token"]},
    )
    assert second_merchant.status_code == 200, second_merchant.text
    second_id = second_merchant.json()["merchant"]["id"]
    switched_second = management.post(
        "/api/auth/switch-scope",
        json={"type": "merchant", "merchant_id": second_id},
        headers={"X-CSRF-Token": back_me["csrf_token"]},
    )
    assert switched_second.status_code == 200, switched_second.text
    switched_me = switched_second.json()
    cross_workspace = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "跨工作空间补单"},
        headers={"X-CSRF-Token": switched_me["csrf_token"]},
    )
    assert cross_workspace.status_code == 404


def test_supplement_concurrent_confirmation_does_not_overwrite(
    management, gateway, data, callback_server, monkeypatch
):
    base_url, _ = callback_server
    _set_notify(data, base_url + "/ok")
    _patch_gateway(monkeypatch, gateway)
    created = create_order(gateway, data, "SUP-RACE-0001", price="1.00")
    assert created.json()["code"] == 1, created.text
    payment_id = _payment_id(created.json()["data"]["orderId"])
    me = login(management, data["merchant_email"], data["merchant_password"])

    def confirm_during_notify(_path: str):
        db = SessionLocal()
        try:
            payment = db.get(Payment, payment_id)
            confirm_payment(db, payment)
            db.commit()
        finally:
            db.close()

    CallbackHandler.hook = confirm_during_notify
    response = management.post(
        f"/api/console/payments/{payment_id}/supplement",
        json={"reason": "并发确认测试"},
        headers=_csrf(me),
    )
    assert response.status_code == 200, response.text
    db = SessionLocal()
    try:
        payment = db.get(Payment, payment_id)
        assert payment.status == "succeeded"
        assert payment.notify_acknowledged is True
        jobs = list(
            db.scalars(
                select(NotificationJob).where(NotificationJob.payment_id == payment_id)
            )
        )
        assert len(jobs) == 1
        assert jobs[0].status == "delivered"
        completion = db.scalar(
            select(ManualCompletion).where(ManualCompletion.payment_id == payment_id)
        )
        assert completion is not None
        assert completion.outcome in {"already_succeeded", "succeeded"}
    finally:
        db.close()
