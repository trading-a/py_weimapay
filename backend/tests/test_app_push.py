from __future__ import annotations

import hashlib
import json
import time

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.management.main import app as management_app
from app.models import AppPushLog, Merchant, NotificationJob, Payment
from conftest import create_order, enable_personal_qr, login


def _push_params(data, *, price="1.00", typ="1", timestamp=None, sign=None):
    ts = int(timestamp if timestamp is not None else time.time())
    supplied = sign
    if supplied is None:
        supplied = hashlib.md5(
            (str(typ) + str(price) + str(ts) + data["key"]).encode("utf-8")
        ).hexdigest()
    return {
        "id": data["mid"],
        "t": str(ts),
        "type": str(typ),
        "price": str(price),
        "sign": supplied,
    }


def test_app_push_confirms_pending_order_and_records_packet(gateway, data):
    enable_personal_qr(data)
    created = create_order(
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
        assert log.mid == data["mid"]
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
    enable_personal_qr(data)
    created = create_order(gateway, data, "APP-PUSH-BAD-1", price="1.00")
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
        assert logs[-1].mid == data["mid"]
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
        assert payment is not None and payment.status == "requires_action"
    finally:
        db.close()


def test_merchant_app_push_monitor_is_scoped_to_own_merchant(management, gateway, data):
    owner = login(management, data["merchant_email"], data["merchant_password"])
    assert owner["active_scope"]["type"] == "merchant"
    enable_personal_qr(data)

    created = create_order(
        gateway,
        data,
        "MERCHANT-MONITOR-1",
        price="1.00",
        notify_url="http://merchant.test/monitor-notify",
    )
    assert created.json()["code"] == 1, created.text
    pushed = gateway.post("/appPush", data=_push_params(data))
    assert pushed.json()["code"] == 1, pushed.text
    bad = gateway.post("/appPush", data=_push_params(data, sign="0" * 32))
    assert bad.json()["code"] == -1

    with SessionLocal() as db:
        other = Merchant(
            public_id="mch_other_monitor",
            name="另一个商户",
            status="active",
            owner_user_id=data["owner_id"],
        )
        db.add(other)
        db.flush()
        other_log = AppPushLog(
            mid="other-mid",
            outcome="accepted",
            success=True,
            response_code=1,
            message="成功",
            merchant_id=other.id,
        )
        db.add(other_log)
        db.commit()
        other_log_id = other_log.id

    listing = management.get("/api/console/app-push")
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["total"] == 2
    assert other_log_id not in {item["id"] for item in body["items"]}
    by_outcome = {item["outcome"]: item for item in body["items"]}
    assert set(by_outcome) == {"accepted", "signature_invalid"}
    accepted = by_outcome["accepted"]
    assert accepted["app_name"] == "测试主应用"
    assert accepted["payment_public_id"] is not None
    assert accepted["notification_job_id"] is not None
    assert by_outcome["signature_invalid"]["payment_public_id"] is None

    detail = management.get(f"/api/console/app-push/{accepted['id']}")
    assert detail.status_code == 200, detail.text
    packet = detail.json()
    assert packet["request"]["params"]["id"] == data["mid"]
    assert "sign" in packet["request"]["params"]
    assert packet["response"]["body"]["code"] == 1
    assert packet["payment"]["public_id"] == accepted["payment_public_id"]
    assert packet["payment"]["merchant_order_no"] == "MERCHANT-MONITOR-1"
    assert packet["notification"] is not None
    assert packet["notification_attempts"] == []

    hidden = management.get(f"/api/console/app-push/{other_log_id}")
    assert hidden.status_code == 404

    filtered = management.get(
        "/api/console/app-push", params={"outcome": "signature_invalid"}
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["outcome"] == "signature_invalid"
    by_keyword = management.get(
        "/api/console/app-push", params={"keyword": "MERCHANT-MONITOR-1"}
    )
    assert by_keyword.status_code == 200
    assert by_keyword.json()["total"] == 1
    assert by_keyword.json()["items"][0]["id"] == accepted["id"]
    by_app = management.get(
        "/api/console/app-push", params={"app_id": data["app_id"]}
    )
    assert by_app.json()["total"] == 2
    unknown_app = management.get(
        "/api/console/app-push", params={"app_id": 999999}
    )
    assert unknown_app.json()["total"] == 0

    summary = management.get("/api/console/app-push/summary")
    assert summary.status_code == 200
    summary_data = summary.json()
    assert summary_data["total"] == 2
    assert summary_data["accepted"] == 1
    assert summary_data["signature_invalid"] == 1
    assert summary_data["last_received_at"] is not None
    summary_by_app = management.get(
        "/api/console/app-push/summary", params={"app_id": data["app_id"]}
    )
    assert summary_by_app.json()["total"] == 2
    summary_unknown_app = management.get(
        "/api/console/app-push/summary", params={"app_id": 999999}
    )
    assert summary_unknown_app.json()["total"] == 0
    assert summary_unknown_app.json()["last_received_at"] is None

    with TestClient(management_app, base_url="http://127.0.0.1:8000") as patron:
        registered = patron.post(
            "/api/auth/register",
            json={
                "email": "apppush-patron@test.local",
                "password": "Patron@123456",
                "display_name": "无商户账号",
            },
        )
        assert registered.status_code == 200, registered.text
        denied = patron.get("/api/console/app-push")
        assert denied.status_code == 403
        assert patron.get("/api/console/app-push/summary").status_code == 403


def test_original_apk_millisecond_get_push_confirms_payment(gateway, data):
    enable_personal_qr(data)
    created = create_order(gateway, data, "ORIGINAL-APK-1", price="1.00")
    assert created.json()["code"] == 1, created.text
    timestamp = str(int(time.time() * 1000))
    sign = hashlib.md5(
        ("1" + "1.0" + timestamp + data["key"]).encode("utf-8")
    ).hexdigest()

    response = gateway.get(
        "/appPush",
        params={
            "t": timestamp,
            "type": "1",
            "price": "1.0",
            "sign": sign,
            "id": data["mid"],
        },
    )
    assert response.status_code == 200
    assert response.json()["code"] == 1
    with SessionLocal() as db:
        payment = db.scalar(
            select(Payment).where(Payment.merchant_order_no == "ORIGINAL-APK-1")
        )
        assert payment is not None and payment.status == "succeeded"


def test_millisecond_timestamp_outside_window_is_rejected(gateway, data):
    enable_personal_qr(data)
    created = create_order(gateway, data, "ORIGINAL-APK-STALE", price="1.00")
    assert created.json()["code"] == 1, created.text
    stale = str(int((time.time() - 3600) * 1000))
    sign = hashlib.md5(
        ("1" + "1.0" + stale + data["key"]).encode("utf-8")
    ).hexdigest()
    response = gateway.get(
        "/appPush",
        params={
            "t": stale,
            "type": "1",
            "price": "1.0",
            "sign": sign,
            "id": data["mid"],
        },
    )
    assert response.json()["code"] == -1
    assert response.json()["msg"] == "时间戳超出允许范围"
    with SessionLocal() as db:
        payment = db.scalar(
            select(Payment).where(Payment.merchant_order_no == "ORIGINAL-APK-STALE")
        )
        assert payment is not None and payment.status == "requires_action"
        log = db.scalar(select(AppPushLog).order_by(AppPushLog.id.desc()))
        assert log.timestamp_text == stale
        assert log.outcome == "timestamp_invalid"


def test_original_apk_heartbeat_accepts_seconds_and_milliseconds(gateway, data):
    for raw in (str(int(time.time())), str(int(time.time() * 1000))):
        sign = hashlib.md5((raw + data["key"]).encode("utf-8")).hexdigest()
        response = gateway.get(
            "/appHeart", params={"t": raw, "sign": sign, "id": data["mid"]}
        )
        assert response.status_code == 200
        assert response.json() == "监控心跳正常！"
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Payment.id))) == 0
        assert db.scalar(select(func.count(NotificationJob.id))) == 0


def test_heartbeat_errors_are_plain_strings_and_do_not_confirm(gateway, data):
    current = str(int(time.time() * 1000))
    valid_sign = hashlib.md5((current + data["key"]).encode("utf-8")).hexdigest()
    bad = gateway.get(
        "/appHeart", params={"t": current, "sign": "0" * 32, "id": data["mid"]}
    )
    assert bad.status_code == 200
    assert bad.json() == "签名校验不通过"
    unknown = gateway.get(
        "/appHeart", params={"t": current, "sign": valid_sign, "id": "no-such-mid"}
    )
    assert unknown.status_code == 200
    assert unknown.json() == "无商户号！"
    stale = str(int((time.time() - 3600) * 1000))
    stale_sign = hashlib.md5((stale + data["key"]).encode("utf-8")).hexdigest()
    expired = gateway.get(
        "/appHeart", params={"t": stale, "sign": stale_sign, "id": data["mid"]}
    )
    assert expired.json() == "时间戳超出允许范围"
    invalid_raw = "not-a-timestamp"
    invalid_sign = hashlib.md5(
        (invalid_raw + data["key"]).encode("utf-8")
    ).hexdigest()
    invalid = gateway.get(
        "/appHeart",
        params={"t": invalid_raw, "sign": invalid_sign, "id": data["mid"]},
    )
    assert invalid.json() == "时间戳无效"
