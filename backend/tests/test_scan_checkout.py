from __future__ import annotations

import base64
import hashlib
import io
import re
import time
from urllib.parse import parse_qs, urlsplit

import pytest
import qrcode
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import AppPublication, ChannelAccount, MerchantApp, NotificationJob, Payment, QrCode
from app.services.control import publish_app
from app.services.payments import close_payment, create_refund, expire_due_payments
from conftest import create_order, enable_personal_qr, login, publication_snapshot, sign_params


def _qr_text_from_html(html: str) -> str:
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    match = re.search(r'src="data:image/png;base64,([^"]+)"', html)
    assert match is not None
    image_bytes = base64.b64decode(match.group(1))
    image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    assert image is not None
    text, _points, _straight = cv2.QRCodeDetector().detectAndDecode(image)
    return text


def _push(gateway, data: dict, *, price: str, typ: str = "1") -> dict:
    timestamp = str(int(time.time()))
    sign = hashlib.md5((typ + price + timestamp + data["key"]).encode()).hexdigest()
    response = gateway.post(
        "/appPush",
        data={
            "id": data["mid"],
            "t": timestamp,
            "type": typ,
            "price": price,
            "sign": sign,
        },
    )
    assert response.status_code == 200
    return response.json()


def test_personal_qr_any_amount_checkout_status_and_attribution(gateway, data):
    qr = enable_personal_qr(data, content="wxp://weimapay-scan-test", name="前台收款码")

    first = create_order(gateway, data, "SCAN-ANY-1", price="10.00", typ="1").json()
    assert first["code"] == 1, first
    assert first["data"]["price"] == "10.00"
    assert first["data"]["reallyPrice"] == "10.00"
    assert first["data"]["isAuto"] == 1
    second = create_order(gateway, data, "SCAN-ANY-2", price="10.00", typ="1").json()
    assert second["code"] == 1, second
    assert second["data"]["price"] == "10.00"
    assert second["data"]["reallyPrice"] == "10.01"

    with SessionLocal() as db:
        payments = list(
            db.scalars(select(Payment).order_by(Payment.id).where(Payment.merchant_order_no.like("SCAN-ANY-%")))
        )
        assert [(p.order_amount, p.amount) for p in payments] == [(1000, 1000), (1000, 1001)]
        assert all(p.qrcode_public_id == qr.public_id for p in payments)
        assert all(p.qrcode_name == "前台收款码" for p in payments)
        assert all(p.qr_mode == "any" and p.channel == "wechat_qr" for p in payments)

    pay_id = "SCAN-HTML-1"
    sign = sign_params(data["mid"], pay_id, "test-param", "1", "10.00", data["key"])
    redirect = gateway.post(
        "/pay/createOrder",
        data={
            "mid": data["mid"],
            "payId": pay_id,
            "param": "test-param",
            "type": "1",
            "price": "10.00",
            "sign": sign,
            "isHtml": "1",
            "notifyUrl": "http://merchant.test/notify",
            "returnUrl": "http://merchant.test/return",
        },
        follow_redirects=False,
    )
    assert redirect.status_code == 302
    path = urlsplit(redirect.headers["location"]).path
    page = gateway.get(path)
    assert page.status_code == 200
    assert "等待选择支付方式" not in page.text
    assert "扫码后需支付" in page.text and "10.02" in page.text
    assert "扫码后输入金额支付" in page.text
    assert "请使用微信支付扫一扫" in page.text
    assert "订单详情" in page.text
    assert _qr_text_from_html(page.text) == "wxp://weimapay-scan-test"
    assert "/static/checkout.js" in page.text
    script = gateway.get("/static/checkout.js")
    assert script.status_code == 200
    assert "pollStatus" in script.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert "style-src 'self'" in page.headers["content-security-policy"]

    status = gateway.get(path + "/status")
    assert status.status_code == 200
    assert status.headers["cache-control"] == "no-store"
    assert status.json()["status"] == "requires_action"
    assert status.json()["redirect_url"] == ""
    assert gateway.post(path + "/start", follow_redirects=False).status_code == 303
    assert gateway.post(path + "/simulate-success").status_code == 409

    wrong_price = _push(gateway, data, price="99.99", typ="1")
    assert wrong_price["code"] == -1
    with SessionLocal() as db:
        html_payment = db.scalar(select(Payment).where(Payment.merchant_order_no == pay_id))
        assert html_payment is not None and html_payment.status == "requires_action"

    pushed = _push(gateway, data, price="10.02", typ="1")
    assert pushed["code"] == 1, pushed
    with SessionLocal() as db:
        html_payment = db.scalar(select(Payment).where(Payment.merchant_order_no == pay_id))
        assert html_payment is not None
        assert html_payment.status == "succeeded"
        assert html_payment.active_amount_key is None
        assert html_payment.qrcode_public_id == qr.public_id
        assert html_payment.qrcode_name == "前台收款码"
        job = db.scalar(select(NotificationJob).where(NotificationJob.payment_id == html_payment.id))
        assert job is not None

    status = gateway.get(path + "/status").json()
    assert status["status"] == "succeeded"
    returned = urlsplit(status["redirect_url"])
    assert returned.netloc == "merchant.test" and returned.path == "/return"
    query = {key: values[0] for key, values in parse_qs(returned.query).items()}
    assert query["price"] == "10.00"
    assert query["reallyPrice"] == "10.02"
    raw = query["mid"] + query["payId"] + query["param"] + query["type"] + query["price"] + query["reallyPrice"] + data["key"]
    assert query["sign"] == hashlib.md5(raw.encode()).hexdigest()

    success_page = gateway.get(path)
    assert "已收到付款" in success_page.text
    assert "returnUrl" not in success_page.text
    assert "price=10.00" in success_page.text and "reallyPrice=10.02" in success_page.text

    reused = create_order(gateway, data, "SCAN-ANY-REUSE", price="10.00", typ="1").json()
    assert reused["code"] == 1
    assert reused["data"]["reallyPrice"] == "10.02"


def test_personal_qr_fixed_amount_rules_and_immutable_attribution(gateway, data):
    qr = enable_personal_qr(
        data,
        content="wxp://weimapay-fixed-test",
        amount_mode="fixed",
        fixed_amount=500,
        name="固定五元码",
    )
    created = create_order(gateway, data, "SCAN-FIXED-1", price="5.00", typ="1").json()
    assert created["code"] == 1, created
    assert created["data"]["reallyPrice"] == "5.00"
    assert created["data"]["isAuto"] == 0

    busy = create_order(gateway, data, "SCAN-FIXED-2", price="5.00", typ="1").json()
    assert busy["code"] == -1 and "固定金额正在支付中" in busy["msg"]
    mismatch = create_order(gateway, data, "SCAN-FIXED-3", price="6.00", typ="1").json()
    assert mismatch["code"] == -1 and "固定金额收款二维码" in mismatch["msg"]

    with SessionLocal() as db:
        payment = db.scalar(select(Payment).where(Payment.merchant_order_no == "SCAN-FIXED-1"))
        assert payment is not None
        assert payment.qrcode_public_id == qr.public_id
        assert payment.qrcode_name == "固定五元码"
        assert payment.qr_mode == "fixed"
        close_payment(db, payment)
        db.commit()

    reused = create_order(gateway, data, "SCAN-FIXED-4", price="5.00", typ="1").json()
    assert reused["code"] == 1

    with SessionLocal() as db:
        qr_row = db.get(QrCode, qr.id)
        assert qr_row is not None
        qr_row.name = "改名后的码"
        db.flush()
        app = db.get(MerchantApp, data["app_id"])
        assert app is not None
        publish_app(db, app)
        db.commit()
        old_payment = db.scalar(select(Payment).where(Payment.merchant_order_no == "SCAN-FIXED-1"))
        assert old_payment is not None and old_payment.qrcode_name == "固定五元码"

    new_order = create_order(gateway, data, "SCAN-FIXED-5", price="5.00", typ="1").json()
    assert new_order["code"] == -1  # SCAN-FIXED-4 still occupies 5.00
    with SessionLocal() as db:
        payment = db.scalar(select(Payment).where(Payment.merchant_order_no == "SCAN-FIXED-4"))
        assert payment is not None
        close_payment(db, payment)
        db.commit()
    new_order = create_order(gateway, data, "SCAN-FIXED-6", price="5.00", typ="1").json()
    assert new_order["code"] == 1
    with SessionLocal() as db:
        payment = db.scalar(select(Payment).where(Payment.merchant_order_no == "SCAN-FIXED-6"))
        assert payment is not None and payment.qrcode_name == "改名后的码"
        qr_row = db.get(QrCode, qr.id)
        assert qr_row is not None
        db.delete(qr_row)
        db.flush()
        app = db.get(MerchantApp, data["app_id"])
        assert app is not None
        publish_app(db, app)
        db.commit()
        db.refresh(payment)
        assert payment.qrcode_public_id == qr.public_id
        assert payment.qrcode_name == "改名后的码"

    no_qr = create_order(gateway, data, "SCAN-NO-QR", price="5.00", typ="1").json()
    assert no_qr["code"] == -1 and "未配置可用收款二维码" in no_qr["msg"]


def test_personal_qr_refund_fails_and_test_provider_is_not_confirmed_by_apppush(gateway, data):
    test_order = create_order(gateway, data, "TEST-NOT-PUSH", price="1.00", typ="1").json()
    assert test_order["code"] == 1
    rejected = _push(gateway, data, price="1.00", typ="1")
    assert rejected["code"] == -1

    enable_personal_qr(data, content="wxp://weimapay-refund-test", amount_mode="fixed", fixed_amount=200)
    created = create_order(gateway, data, "SCAN-REFUND-1", price="2.00", typ="1").json()
    assert created["code"] == 1
    assert _push(gateway, data, price="2.00", typ="1")["code"] == 1

    with SessionLocal() as db:
        payment = db.scalar(select(Payment).where(Payment.merchant_order_no == "SCAN-REFUND-1"))
        assert payment is not None and payment.status == "succeeded"
        refund = create_refund(db, payment, amount=200, reason="test")
        db.commit()
        assert refund.status == "failed"
        assert "不支持在线退款" in refund.failure_reason
        db.refresh(payment)
        assert payment.refunded_amount == 0
        assert payment.refund_pending_amount == 0


def test_checkout_status_invalid_token(gateway, data):
    assert gateway.get("/c/not-a-token/status").status_code == 404


def test_console_payment_list_exposes_and_filters_qrcode(management, gateway, data):
    qr = enable_personal_qr(data, content="wxp://weimapay-list-test", name="列表归属码")
    created = create_order(gateway, data, "SCAN-LIST-1", price="4.00", typ="1").json()
    assert created["code"] == 1
    me = login(management, data["merchant_email"], data["merchant_password"])
    assert me["active_scope"]["type"] == "merchant"
    listing = management.get(
        "/api/console/payments", params={"qrcode_public_id": qr.public_id}
    )
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["qrcode_public_id"] == qr.public_id
    assert item["qrcode_name"] == "列表归属码"
    assert item["order_amount"] == 400 and item["amount"] == 400
    other = management.get(
        "/api/console/payments", params={"qrcode_public_id": "qr_not_exists"}
    ).json()
    assert other["total"] == 0


def test_expired_personal_qr_payment_releases_amount_key(gateway, data):
    enable_personal_qr(data, content="wxp://weimapay-expire-test")
    first = create_order(gateway, data, "SCAN-EXPIRE-1", price="3.00", typ="1").json()
    assert first["code"] == 1 and first["data"]["reallyPrice"] == "3.00"
    with SessionLocal() as db:
        payment = db.scalar(select(Payment).where(Payment.merchant_order_no == "SCAN-EXPIRE-1"))
        assert payment is not None
        payment.expires_at = payment.created_at.replace(year=2020)
        db.commit()
        expired = expire_due_payments(db)
        db.commit()
        assert expired == 1
        db.refresh(payment)
        assert payment.status == "expired" and payment.active_amount_key is None
    second = create_order(gateway, data, "SCAN-EXPIRE-2", price="3.00", typ="1").json()
    assert second["code"] == 1 and second["data"]["reallyPrice"] == "3.00"


def _qr_png(text: str) -> bytes:
    image = qrcode.make(text)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_qrcode_management_republishes_publication(management, data, monkeypatch):
    monkeypatch.setattr(
        "app.services.qrcodes.recognize_image",
        lambda *_args, **_kwargs: {
            "available": True,
            "recognized": True,
            "decoded_text": "wxp://republish-test",
            "ocr_text": "",
            "lines": [],
            "warning": "",
        },
    )
    me = login(management, data["merchant_email"], data["merchant_password"])
    headers = {"X-CSRF-Token": me["csrf_token"]}
    created = management.post(
        "/api/console/qrcodes",
        headers=headers,
        files={"file": ("scan.png", _qr_png("wxp://republish-test"), "image/png")},
        data={
            "name": "发布快照测试码",
            "app_public_id": data["app_public_id"],
            "channel": "wechat_qr",
            "amount_mode": "any",
            "content": "",
            "remark": "",
        },
    )
    assert created.status_code == 200, created.text
    qr = created.json()["qrcode"]
    snapshot = publication_snapshot(data["app_id"])
    assert [(item["public_id"], item["content"]) for item in snapshot["qrcodes"]] == [
        (qr["qr_id"], "wxp://republish-test")
    ]

    patched = management.patch(
        f"/api/console/qrcodes/{qr['id']}",
        headers=headers,
        json={"amount_mode": "fixed", "fixed_amount": 1880, "content": "wxp://manual-override"},
    )
    assert patched.status_code == 200, patched.text
    snapshot = publication_snapshot(data["app_id"])
    assert snapshot["qrcodes"][0]["amount_mode"] == "fixed"
    assert snapshot["qrcodes"][0]["fixed_amount"] == 1880
    assert snapshot["qrcodes"][0]["content"] == "wxp://manual-override"

    disabled = management.patch(
        f"/api/console/qrcodes/{qr['id']}", headers=headers, json={"status": "disabled"}
    )
    assert disabled.status_code == 200
    assert publication_snapshot(data["app_id"])["qrcodes"] == []

    enabled = management.patch(
        f"/api/console/qrcodes/{qr['id']}", headers=headers, json={"status": "active"}
    )
    assert enabled.status_code == 200
    assert len(publication_snapshot(data["app_id"])["qrcodes"]) == 1
    deleted = management.delete(f"/api/console/qrcodes/{qr['id']}", headers=headers)
    assert deleted.status_code == 200
    assert publication_snapshot(data["app_id"])["qrcodes"] == []
