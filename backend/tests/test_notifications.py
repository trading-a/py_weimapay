from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import MerchantApp, NotificationAttempt, NotificationJob, Payment
from app.services.control import update_app
from app.services.notifications import run_worker_once
from app.services.payments import interface_state
from conftest import create_order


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


def test_interface_callback_delivery_ack_changes_state(gateway, data, callback_server):
    base_url, paths = callback_server
    _set_notify(data, base_url + "/ok?from=callback")
    item = _create_and_pay(gateway, data, "CB-OK-0001")
    assert gateway.get("/pay/getOrder", params={"orderId": item["orderId"]}).json()["data"]["state"] == 2
    assert gateway.get("/pay/checkOrder", params={"orderId": item["orderId"]}).json()["code"] == 1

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
