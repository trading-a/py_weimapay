from __future__ import annotations

import hashlib
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.core.timeutil import now_utc
from app.management import console as console_api
from app.management.main import app as management_app
from app.models import AuditLog, MerchantApp, NotificationAttempt, NotificationJob, Payment
from app.services.control import update_app
from app.services.notifications import resend_notification, run_worker_once
from app.services.payments import interface_state
from conftest import create_order, login


class CallbackHandler(BaseHTTPRequestHandler):
    paths: list[str] = []

    def do_GET(self):  # noqa: N802
        CallbackHandler.paths.append(self.path)
        body = b"success" if self.path.startswith("/ok") else b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):  # noqa: D401
        return


@pytest.fixture
def callback_server():
    CallbackHandler.paths = []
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


def _create_and_pay(gateway, data, pay_id):
    response = create_order(gateway, data, pay_id)
    assert response.json()["code"] == 1, response.text
    item = response.json()["data"]
    path = urlsplit(item["payUrl"]).path
    gateway.post(path + "/start", data={"channel": "wechat_qr"}, follow_redirects=False)
    gateway.post(path + "/simulate-success", follow_redirects=False)
    return item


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


def test_interface_callback_delivery_ack_changes_state(gateway, data, callback_server):
    base_url, paths = callback_server
    _set_notify(data, base_url + "/ok?from=callback")
    item = _create_and_pay(gateway, data, "CB-OK-0001")
    pending = gateway.get("/pay/getOrder", params={"orderId": item["orderId"]}).json()
    assert pending["data"]["state"] == 2
    assert "payId=CB-OK-0001" in pending["data"]["returnUrl"]

    db = SessionLocal()
    try:
        processed = run_worker_once(db)
        assert processed == 1
        payment = db.scalar(select(Payment).where(Payment.order_no == item["orderId"]))
        db.refresh(payment)
        assert payment.notify_acknowledged is True
        assert interface_state(payment) == 1
        job = db.scalar(select(NotificationJob).where(NotificationJob.payment_id == payment.id))
        assert job.status == "delivered"
        attempt = db.scalar(
            select(NotificationAttempt).where(NotificationAttempt.job_id == job.id)
        )
        assert attempt is not None
        assert attempt.success is True
        assert attempt.request_method == "GET"
        assert attempt.response_status == 200
        assert attempt.response_body == "success"
        assert "key=" not in attempt.request_url
        assert data["key"] not in attempt.request_url
        assert attempt.duration_ms >= 0
    finally:
        db.close()
    assert len(paths) == 1
    parsed = urlsplit(paths[0])
    query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    assert query["from"] == "callback"
    assert query["payId"] == "CB-OK-0001"
    raw = (
        query["mid"]
        + query["payId"]
        + query["param"]
        + query["type"]
        + query["price"]
        + query["reallyPrice"]
        + data["key"]
    )
    assert query["sign"] == hashlib.md5(raw.encode()).hexdigest()
    assert gateway.get("/pay/getOrder", params={"orderId": item["orderId"]}).json()["data"]["state"] == 1


def test_interface_callback_requires_exact_success_and_keeps_state_two(gateway, data, callback_server):
    base_url, paths = callback_server
    _set_notify(data, base_url + "/bad")
    item = _create_and_pay(gateway, data, "CB-BAD-0001")
    db = SessionLocal()
    try:
        processed = run_worker_once(db)
        assert processed == 1
        payment = db.scalar(select(Payment).where(Payment.order_no == item["orderId"]))
        db.refresh(payment)
        assert payment.notify_acknowledged is False
        assert interface_state(payment) == 2
        job = db.scalar(select(NotificationJob).where(NotificationJob.payment_id == payment.id))
        assert job.status == "retrying"
        assert job.last_error == "商户未返回 success"
        attempt = db.scalar(
            select(NotificationAttempt).where(NotificationAttempt.job_id == job.id)
        )
        assert attempt is not None
        assert attempt.success is False
        assert attempt.response_status == 200
        assert attempt.response_body == "ok"
        assert attempt.error_message == "商户未返回 success"
    finally:
        db.close()
    assert len(paths) == 1


def test_resend_notification_service_clears_stale_fields_and_noops_in_progress():
    db = SessionLocal()
    try:
        now = now_utc()
        job = NotificationJob(
            event_id="evt-resend-unit-1",
            event_type="payment.succeeded",
            payment_id=1,
            merchant_id=1,
            app_id=1,
            request_url="http://merchant.test/notify",
            request_body="",
            status="delivered",
            attempts=3,
            next_attempt_at=now,
            lease_token="lease-token",
            lease_until=now,
            last_http_status=200,
            last_error="old error",
            last_attempt_at=now,
            delivered_at=now,
            created_at=now,
            updated_at=now,
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        resend_notification(db, job)
        db.commit()
        db.refresh(job)
        assert job.status == "pending"
        assert job.attempts == 0
        assert job.next_attempt_at == now
        assert job.lease_token is None and job.lease_until is None
        assert job.last_error == ""
        assert job.last_http_status is None
        assert job.last_attempt_at is None
        assert job.delivered_at is None

        job.status = "failed"
        job.attempts = 5
        job.last_http_status = 500
        job.last_attempt_at = now
        job.last_error = "failed"
        job.delivered_at = None
        db.commit()
        resend_notification(db, job)
        db.commit()
        db.refresh(job)
        assert job.status == "pending"
        assert job.attempts == 0
        assert job.last_http_status is None
        assert job.last_attempt_at is None
        assert job.last_error == ""

        for status_value in ("pending", "retrying", "delivering"):
            next_at = now + timedelta(seconds=30)
            job.status = status_value
            job.attempts = 2
            job.last_error = "keep me"
            job.next_attempt_at = next_at
            job.last_http_status = 500
            job.last_attempt_at = now
            job.lease_token = "keep-token"
            job.lease_until = next_at
            db.commit()
            resend_notification(db, job)
            db.commit()
            db.refresh(job)
            assert job.status == status_value
            assert job.attempts == 2
            assert job.last_error == "keep me"
            assert job.next_attempt_at == next_at
            assert job.last_http_status == 500
            assert job.last_attempt_at == now
            assert job.lease_token == "keep-token"
    finally:
        db.close()


def test_management_resend_delivered_notification_requeues_and_audits(
    management, gateway, data, callback_server, monkeypatch
):
    base_url, paths = callback_server
    _set_notify(data, base_url + "/ok")
    _patch_gateway(monkeypatch, gateway)
    item = _create_and_pay(gateway, data, "RESEND-OK-0001")
    db = SessionLocal()
    try:
        assert run_worker_once(db) == 1
        payment = db.scalar(select(Payment).where(Payment.order_no == item["orderId"]))
        job = db.scalar(select(NotificationJob).where(NotificationJob.payment_id == payment.id))
        assert job is not None and job.status == "delivered"
        assert payment.notify_acknowledged is True
        job_id = job.id
        payment_id = payment.id
    finally:
        db.close()
    assert len(paths) == 1

    me = login(management, data["merchant_email"], data["merchant_password"])
    no_csrf = management.post(f"/api/console/notifications/{job_id}/resend")
    assert no_csrf.status_code == 403
    response = management.post(
        f"/api/console/notifications/{job_id}/resend",
        headers=_csrf(me),
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True, "status": "pending"}

    db = SessionLocal()
    try:
        job = db.get(NotificationJob, job_id)
        db.refresh(job)
        assert job.status == "pending"
        assert job.attempts == 0
        assert job.delivered_at is None
        assert job.last_http_status is None
        assert job.last_attempt_at is None
        assert job.last_error == ""
        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.action == "notification.resend",
                AuditLog.target_id == str(job_id),
            )
        )
        assert audit is not None
        assert audit.actor_user_id == data["owner_id"]
        payment = db.get(Payment, payment_id)
        assert payment.notify_acknowledged is True
        assert run_worker_once(db) == 1
        db.refresh(job)
        assert job.status == "delivered"
        assert job.attempts == 1
        assert job.delivered_at is not None
        attempt_count = db.scalar(
            select(func.count(NotificationAttempt.id)).where(
                NotificationAttempt.job_id == job_id
            )
        )
        assert attempt_count == 2
    finally:
        db.close()
    assert len(paths) == 2


def test_management_resend_retrying_is_noop_and_other_merchant_is_hidden(
    management, gateway, data, callback_server, monkeypatch
):
    base_url, _ = callback_server
    _set_notify(data, base_url + "/bad")
    _patch_gateway(monkeypatch, gateway)
    item = _create_and_pay(gateway, data, "RESEND-RETRY-0001")
    db = SessionLocal()
    try:
        assert run_worker_once(db) == 1
        payment = db.scalar(select(Payment).where(Payment.order_no == item["orderId"]))
        job = db.scalar(select(NotificationJob).where(NotificationJob.payment_id == payment.id))
        assert job is not None and job.status == "retrying"
        job_id = job.id
        before = (
            job.status,
            job.attempts,
            job.next_attempt_at,
            job.last_error,
            job.last_attempt_at,
            job.last_http_status,
        )
    finally:
        db.close()

    me = login(management, data["merchant_email"], data["merchant_password"])
    response = management.post(
        f"/api/console/notifications/{job_id}/resend",
        headers=_csrf(me),
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True, "status": "retrying"}
    db = SessionLocal()
    try:
        job = db.get(NotificationJob, job_id)
        db.refresh(job)
        assert (
            job.status,
            job.attempts,
            job.next_attempt_at,
            job.last_error,
            job.last_attempt_at,
            job.last_http_status,
        ) == before
    finally:
        db.close()

    with TestClient(management_app, base_url="http://127.0.0.1:8000") as second:
        registered = second.post(
            "/api/auth/register",
            json={
                "email": "resend-second@test.local",
                "password": "Register#2026",
                "display_name": "第二商户",
                "merchant_name": "第二商户",
            },
        )
        assert registered.status_code == 200, registered.text
        second_me = registered.json()
        other = second.post(
            f"/api/console/notifications/{job_id}/resend",
            headers={"X-CSRF-Token": second_me["csrf_token"]},
        )
        assert other.status_code == 404
