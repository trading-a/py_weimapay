from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qs, urlsplit

from conftest import legacy_create, legacy_sign


def test_legacy_create_query_checkout_and_result(gateway, data):
    response = legacy_create(gateway, data, "LEGACY-0001", price="1.20")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 1
    assert body["msg"] == "成功"
    item = body["data"]
    assert item["payId"] == "LEGACY-0001"
    assert item["payType"] == 1
    assert item["price"] == "1.20"
    assert item["reallyPrice"] == "1.20"
    assert item["isAuto"] == 0
    assert item["state"] == 0
    assert item["timeOut"] == 5
    assert re.fullmatch(r"\d{18}", item["orderId"])
    assert "/c/" in item["payUrl"]

    order = gateway.get("/pay/getOrder", params={"orderId": item["orderId"]}).json()
    assert order["code"] == 1
    assert order["data"]["state"] == 0
    assert gateway.get("/pay/checkOrder", params={"orderId": item["orderId"]}).json()["code"] == -1

    path = urlsplit(item["payUrl"]).path
    page = gateway.get(path)
    assert page.status_code == 200
    assert "等待选择支付方式" in page.text
    # 模拟/真实付款后的 303 会跳到商户登记的返回地址；form-action 'self' 会在真实浏览器里
    # 阻断这次跨域表单跳转，因此收银台 CSP 不能包含只允许同源的表单限制。
    assert "form-action 'self'" not in page.headers.get("content-security-policy", "")

    started = gateway.post(path + "/start", data={"channel": "wechat_qr"}, follow_redirects=False)
    assert started.status_code == 303
    assert "模拟支付成功" in gateway.get(path).text

    paid = gateway.post(path + "/simulate-success", follow_redirects=False)
    assert paid.status_code == 303
    returned = urlsplit(paid.headers["location"])
    assert returned.netloc == "merchant.test"
    query = {key: values[0] for key, values in parse_qs(returned.query).items()}
    assert query["payId"] == "LEGACY-0001"
    assert query["param"] == "test-param"
    assert query["price"] == "1.20"
    assert query["reallyPrice"] == "1.20"
    raw = (
        query["mid"]
        + query["payId"]
        + query["param"]
        + query["type"]
        + query["price"]
        + query["reallyPrice"]
        + data["legacy_key"]
    )
    assert query["sign"] == hashlib.md5(raw.encode()).hexdigest()

    after = gateway.get("/pay/getOrder", params={"orderId": item["orderId"]}).json()
    assert after["data"]["state"] == 1
    check = gateway.get("/pay/checkOrder", params={"orderId": item["orderId"]}).json()
    assert check["code"] == 1
    assert "payId=LEGACY-0001" in check["data"]


def test_legacy_rejects_bad_signature_and_duplicate_order(gateway, data):
    first = legacy_create(gateway, data, "DUP-0001")
    assert first.json()["code"] == 1
    duplicate = legacy_create(gateway, data, "DUP-0001")
    assert duplicate.json()["code"] == -1
    assert "订单号已存在" in duplicate.json()["msg"]

    bad = gateway.get(
        "/createOrder",
        params={
            "mid": data["legacy_mid"],
            "payId": "BAD-SIGN-1",
            "type": "1",
            "price": "1.00",
            "sign": "0" * 32,
        },
    ).json()
    assert bad["code"] == -1
    assert bad["msg"] == "签名错误"

    wrong_mid = legacy_create(gateway, {**data, "legacy_mid": "999999"}, "NO-MID-01")
    assert wrong_mid.json()["code"] == -6


def test_legacy_post_form_and_is_html_redirect(gateway, data):
    pay_id = "FORM-0001"
    sign = legacy_sign(data["legacy_mid"], pay_id, "中文参数", "2", "2.50", data["legacy_key"])
    response = gateway.post(
        "/createOrder",
        data={
            "mid": data["legacy_mid"],
            "payId": pay_id,
            "param": "中文参数",
            "type": "2",
            "price": "2.50",
            "sign": sign,
            "isHtml": "1",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "/c/" in response.headers["location"]

    duplicate_params = gateway.get(
        "/createOrder",
        params=[
            ("mid", data["legacy_mid"]),
            ("mid", data["legacy_mid"]),
            ("payId", "DUP-PARAM-01"),
            ("type", "1"),
            ("price", "1.00"),
            ("sign", "abc"),
        ],
    )
    assert duplicate_params.json()["code"] == -1


def test_legacy_rejects_unregistered_callback_domain(gateway, data):
    response = legacy_create(
        gateway, data, "BAD-CALLBACK-1", notify_url="http://127.0.0.1:9999/notify"
    )
    assert response.json()["code"] == -1
    assert "回调地址" in response.json()["msg"]


def test_getpayurl_and_payinfo_routes(gateway, data):
    assert gateway.get("/getpayurl").text == "127.0.0.1:8001"
    created = legacy_create(gateway, data, "INFO-0001").json()["data"]
    info = gateway.get("/pay/payinfo", params={"orderId": created["orderId"]}, follow_redirects=False)
    assert info.status_code == 302
    assert "/c/" in info.headers["location"]
    assert gateway.get("/pay/payinfo", params={"orderId": "not-there"}).status_code == 404
