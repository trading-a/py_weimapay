from __future__ import annotations

import json
from urllib.parse import urlsplit

from conftest import v2_headers


def test_v2_signature_idempotency_query_and_nonce(gateway, data):
    payload = {
        "merchant_order_no": "V2-ORDER-0001",
        "amount": 1090,
        "currency": "CNY",
        "description": "测试订单",
        "metadata": {"sku": "pro"},
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path = "/v1/payments"
    headers = v2_headers(data, "POST", path, body)
    created = gateway.post(path, content=body, headers=headers)
    assert created.status_code == 201, created.text
    payment = created.json()["data"]
    assert payment["status"] == "pending"
    assert payment["amount"] == 1090
    assert "/c/" in payment["checkout_url"]

    retry = gateway.post(path, content=body, headers=v2_headers(data, "POST", path, body))
    assert retry.status_code == 200
    assert retry.json()["data"]["payment_id"] == payment["payment_id"]

    changed = dict(payload, amount=2090)
    changed_body = json.dumps(changed, ensure_ascii=False, separators=(",", ":")).encode()
    conflict = gateway.post(path, content=changed_body, headers=v2_headers(data, "POST", path, changed_body))
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "ORDER_NO_CONFLICT"

    get_path = f"/v1/payments/{payment['payment_id']}"
    fetched = gateway.get(get_path, headers=v2_headers(data, "GET", get_path))
    assert fetched.status_code == 200
    assert fetched.json()["data"]["payment_id"] == payment["payment_id"]

    by_order = "/v1/payments/by-order/V2-ORDER-0001"
    found = gateway.get(by_order, headers=v2_headers(data, "GET", by_order))
    assert found.status_code == 200
    assert found.json()["data"]["payment_id"] == payment["payment_id"]

    reuse = v2_headers(data, "GET", get_path, nonce="fixed-nonce-for-reuse")
    assert gateway.get(get_path, headers=reuse).status_code == 200
    assert gateway.get(get_path, headers=reuse).json()["code"] == "NONCE_REUSED"

    invalid = gateway.get(
        get_path,
        headers={
            "X-Key-Id": data["v2_key_id"],
            "X-Timestamp": reuse["X-Timestamp"],
            "X-Nonce": "another-nonce-123456",
            "X-Signature": "f" * 64,
        },
    )
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "SIGNATURE_INVALID"


def test_v2_close_and_refund_flow(gateway, data):
    def create(order_no: str, amount: int = 1000):
        raw = json.dumps(
            {
                "merchant_order_no": order_no,
                "amount": amount,
                "currency": "CNY",
                "channel": "wechat_qr",
            },
            separators=(",", ":"),
        ).encode()
        response = gateway.post("/v1/payments", content=raw, headers=v2_headers(data, "POST", "/v1/payments", raw))
        assert response.status_code == 201, response.text
        return response.json()["data"]

    closable = create("V2-CLOSE-0001")
    close_path = f"/v1/payments/{closable['payment_id']}/close"
    closed = gateway.post(close_path, headers=v2_headers(data, "POST", close_path, b""))
    assert closed.status_code == 200
    assert closed.json()["data"]["status"] == "canceled"
    assert gateway.post(close_path, headers=v2_headers(data, "POST", close_path, b"")).status_code == 200

    payment = create("V2-REFUND-0001", 1000)
    checkout_path = urlsplit(payment["checkout_url"]).path
    assert gateway.post(checkout_path + "/start", data={}, follow_redirects=False).status_code == 303
    assert gateway.post(checkout_path + "/simulate-success", follow_redirects=False).status_code == 303
    paid_get = f"/v1/payments/{payment['payment_id']}"
    paid = gateway.get(paid_get, headers=v2_headers(data, "GET", paid_get)).json()["data"]
    assert paid["status"] == "succeeded"
    assert paid["fee_amount"] == 5

    refund_path = f"/v1/payments/{payment['payment_id']}/refunds"
    refund_raw = json.dumps(
        {"merchant_refund_no": "V2-RF-0001", "amount": 300, "reason": "部分退款"},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    headers = v2_headers(data, "POST", refund_path, refund_raw)
    refund = gateway.post(refund_path, content=refund_raw, headers=headers)
    assert refund.status_code == 201, refund.text
    assert refund.json()["data"]["status"] == "succeeded"
    assert refund.json()["data"]["amount"] == 300

    retry_headers = v2_headers(data, "POST", refund_path, refund_raw)
    retry = gateway.post(refund_path, content=refund_raw, headers=retry_headers)
    assert retry.status_code == 200
    assert retry.json()["data"]["refund_id"] == refund.json()["data"]["refund_id"]

    too_much_raw = json.dumps(
        {"merchant_refund_no": "V2-RF-0002", "amount": 800},
        separators=(",", ":"),
    ).encode()
    too_much = gateway.post(
        refund_path, content=too_much_raw, headers=v2_headers(data, "POST", refund_path, too_much_raw)
    )
    assert too_much.status_code == 409
    assert too_much.json()["code"] in {"REFUND_EXCEEDS_AVAILABLE", "GATEWAY_OPERATION_FAILED"}

    refund_get = f"/v1/refunds/{refund.json()['data']['refund_id']}"
    got = gateway.get(refund_get, headers=v2_headers(data, "GET", refund_get))
    assert got.status_code == 200
    assert got.json()["data"]["status"] == "succeeded"

