from __future__ import annotations

import hashlib
import json
import time

from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.models import AppPushLog, NotificationJob, Payment
from conftest import legacy_create


def _push_params(data, *, price="1.00", typ="1", timestamp=None, sign=None):
    ts = int(timestamp if timestamp is not None else time.time())
    supplied = sign
    if supplied is None:
        supplied = hashlib.md5(
            (str(typ) + str(price) + str(ts) + data["legacy_key"]).encode("utf-8")
        ).hexdigest()
    return {
        "id": data["legacy_mid"],
        "t": str(ts),
        "type": str(typ),
        "price": str(price),
        "sign": supplied,
    }


def test_app_push_confirms_pending_order_and_records_packet(gateway, data):
    created = legacy_create(
        gateway, data, "APP-PUSH-OK-1", price="1.00", notify_url="http://merchant.test/app-notify"
    )
    assert created.json()["code"] == 1, created.text
    params = _push_params(data)

    response = gateway.post("/appPush", data=params)
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 1 and body["msg"] == "成功"

    db = SessionLocal()
    try:
        payment = db.scalar(select(Payment).where(Payment.merchant_order_no == "APP-PUSH-OK-1"))
        assert payment is not None
        assert payment.status == "succeeded"
        assert payment.paid_at is not None
        job = db.scalar(select(NotificationJob).where(NotificationJob.payment_id == payment.id))
        assert job is not None and job.event_type == "payment.succeeded"
        logs = list(db.scalars(select(AppPushLog).order_by(AppPushLog.id)))
        assert len(logs) == 1
        log = logs[0]
        assert log.success is True and log.outcome == "accepted"
        assert log.response_code == 1
        assert log.mid == data["legacy_mid"]
        assert log.payment_id == payment.id
        assert log.notification_job_id == job.id
        assert log.request_method == "POST"
        assert log.request_url.endswith("/appPush")
        assert log.client_ip
        assert json.loads(log.request_params)["sign"] == params["sign"]
        assert "sign=" in log.request_body
        assert json.loads(log.response_body)["code"] == 1
        assert json.loads(log.request_headers).get("content-type", "").startswith(
            "application/x-www-form-urlencoded"
        )
    finally:
        db.close()

    # 同一上报再次到达时，平台不重复确认或再创建通知任务，但保留第二次请求记录。
    duplicate = gateway.post("/appPush", data=params)
    assert duplicate.status_code == 200
    assert duplicate.json()["code"] == -1
    db = SessionLocal()
    try:
        logs = list(db.scalars(select(AppPushLog).order_by(AppPushLog.id)))
        assert len(logs) == 2
        assert logs[-1].outcome == "no_order" and logs[-1].success is False
        assert db.scalar(
            select(func.count(NotificationJob.id)).where(
                NotificationJob.payment_id == logs[0].payment_id
            )
        ) == 1
    finally:
        db.close()


def test_app_push_rejections_are_all_recorded(gateway, data):
    created = legacy_create(gateway, data, "APP-PUSH-BAD-1", price="1.00")
    assert created.json()["code"] == 1, created.text
    now = int(time.time())

    bad = gateway.post("/appPush", data=_push_params(data, sign="0" * 32))
    assert bad.json()["code"] == -1
    assert bad.json()["msg"] == "签名校验不通过"

    stale = gateway.post("/appPush", data=_push_params(data, timestamp=now - 3600))
    assert stale.json()["code"] == -1
    assert stale.json()["msg"] == "时间戳超出允许范围"

    unknown = gateway.post(
        "/appPush", data={"id": "no-such-mid", "t": str(now), "type": "1", "price": "1.00", "sign": "x"}
    )
    assert unknown.json()["code"] == -1
    assert unknown.json()["msg"] == "商户号不存在"

    # 验签正确但没有匹配订单也留痕，方便现场核对 App 是否报错了金额/渠道。
    no_order = gateway.post("/appPush", data=_push_params(data, price="2.00"))
    assert no_order.json()["code"] == -1
    assert no_order.json()["msg"] == "无可支付订单"

    db = SessionLocal()
    try:
        logs = list(db.scalars(select(AppPushLog).order_by(AppPushLog.id)))
        assert [item.outcome for item in logs] == [
            "signature_invalid",
            "timestamp_invalid",
            "merchant_not_found",
            "no_order",
        ]
        assert all(item.success is False and item.response_code == -1 for item in logs)
        assert logs[-1].mid == data["legacy_mid"]
        assert logs[0].merchant_id == data["merchant_id"]
        assert logs[0].payment_id is None
        assert "application/x-www-form-urlencoded" in logs[0].request_headers
        bad_signature = logs[0]
        assert bad_signature.outcome == "signature_invalid"
        assert json.loads(bad_signature.request_params)["sign"] == "0" * 32
        assert "sign=00000000000000000000000000000000" in bad_signature.request_body
        assert json.loads(bad_signature.response_body)["msg"] == "签名校验不通过"
        bad_headers = json.loads(bad_signature.request_headers)
        assert bad_headers["content-type"].startswith("application/x-www-form-urlencoded")
        assert bad_headers.get("host")
        payment = db.scalar(select(Payment).where(Payment.merchant_order_no == "APP-PUSH-BAD-1"))
        assert payment is not None and payment.status == "pending"
    finally:
        db.close()
