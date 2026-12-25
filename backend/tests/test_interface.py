from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qs, urlsplit

from app.core.config import get_settings
from conftest import create_order, sign_params


def test_create_order_query_checkout_and_result(gateway, data):
    response = create_order(gateway, data, "IFACE-0001", price="1.20")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 1
    assert body["msg"] == "成功"
    item = body["data"]
    assert item["payId"] == "IFACE-0001"
    assert item["param"] == "test-param"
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
    assert order["data"]["param"] == "test-param"
    assert order["data"]["returnUrl"] == ""

    path = urlsplit(item["payUrl"]).path
    page = gateway.get(path)
    assert page.status_code == 200
    assert "等待选择支付方式" not in page.text
    assert "模拟支付成功" in page.text
    assert "微信支付" in page.text
    assert "测试渠道" in page.text
    assert "订单详情" in page.text
    assert "/static/checkout.css" in page.text
    assert gateway.get("/static/checkout.css").status_code == 200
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
    assert query["payId"] == "IFACE-0001"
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
        + data["key"]
    )
    assert query["sign"] == hashlib.md5(raw.encode()).hexdigest()

    paid_page = gateway.get(path)
    assert paid_page.status_code == 200
    assert "已收到付款" in paid_page.text

    after = gateway.get("/pay/getOrder", params={"orderId": item["orderId"]}).json()
    assert after["data"]["state"] == 1
    returned_url = urlsplit(after["data"]["returnUrl"])
    assert returned_url.netloc == "merchant.test"
    returned_query = {key: values[0] for key, values in parse_qs(returned_url.query).items()}
    assert returned_query["payId"] == "IFACE-0001"
    signed_raw = (
        returned_query["mid"]
        + returned_query["payId"]
        + returned_query["param"]
        + returned_query["type"]
        + returned_query["price"]
        + returned_query["reallyPrice"]
        + data["key"]
    )
    assert returned_query["sign"] == hashlib.md5(signed_raw.encode()).hexdigest()


def test_interface_rejects_bad_signature_and_duplicate_order(gateway, data):
    first = create_order(gateway, data, "DUP-0001")
    assert first.json()["code"] == 1
    duplicate = create_order(gateway, data, "DUP-0001")
    assert duplicate.json()["code"] == -1
    assert "订单号已存在" in duplicate.json()["msg"]

    bad = gateway.get(
        "/pay/createOrder",
        params={
            "mid": data["mid"],
            "payId": "BAD-SIGN-1",
            "type": "1",
            "price": "1.00",
            "sign": "0" * 32,
        },
    ).json()
    assert bad["code"] == -1
    assert bad["msg"] == "签名错误"

    wrong_mid = create_order(gateway, {**data, "mid": "999999"}, "NO-MID-01")
    assert wrong_mid.json()["code"] == -6


def test_interface_post_form_and_is_html_redirect(gateway, data):
    pay_id = "FORM-0001"
    sign = sign_params(data["mid"], pay_id, "中文参数", "2", "2.50", data["key"])
    response = gateway.post(
        "/pay/createOrder",
        data={
            "mid": data["mid"],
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
        "/pay/createOrder",
        params=[
            ("mid", data["mid"]),
            ("mid", data["mid"]),
            ("payId", "DUP-PARAM-01"),
            ("type", "1"),
            ("price", "1.00"),
            ("sign", "abc"),
        ],
    )
    assert duplicate_params.json()["code"] == -1


def test_interface_rejects_unregistered_callback_domain(gateway, data):
    response = create_order(
        gateway, data, "BAD-CALLBACK-1", notify_url="http://127.0.0.1:9999/notify"
    )
    assert response.json()["code"] == -1
    assert "回调地址" in response.json()["msg"]


def test_get_pay_url_and_pay_info_routes(gateway, data):
    assert gateway.get("/pay/getPayUrl").text == "127.0.0.1:8001"
    created = create_order(gateway, data, "INFO-0001").json()["data"]
    info = gateway.get("/pay/payInfo", params={"orderId": created["orderId"]}, follow_redirects=False)
    assert info.status_code == 302
    assert "/c/" in info.headers["location"]
    assert gateway.get("/pay/payInfo", params={"orderId": "not-there"}).status_code == 404


def test_get_pay_url_returns_multiple_deduplicated_hosts(gateway, monkeypatch):
    monkeypatch.setattr(
        get_settings(),
        "gateway_public_urls",
        "https://pay1.example.com/one, https://pay2.example.com:8443/two\n"
        "https://pay1.example.com/duplicate",
    )
    response = gateway.get("/pay/getPayUrl")
    assert response.status_code == 200
    assert response.text == "pay1.example.com\npay2.example.com:8443"


def test_get_pay_url_falls_back_and_ignores_invalid_entries(gateway, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "gateway_public_urls", " , not-a-url, https://pay3.example.com/path")
    assert gateway.get("/pay/getPayUrl").text == "pay3.example.com"

    monkeypatch.setattr(settings, "gateway_public_urls", "   ")
    assert gateway.get("/pay/getPayUrl").text == "127.0.0.1:8001"


def test_interface_accepts_json_post_for_create_and_query(gateway, data):
    pay_id = "JSON-0001"
    payload = {
        "mid": data["mid"],
        "payId": pay_id,
        "param": "json-param",
        "type": "1",
        "price": "1.00",
        "sign": sign_params(data["mid"], pay_id, "json-param", "1", "1.00", data["key"]),
    }
    created = gateway.post("/pay/createOrder", json=payload)
    assert created.status_code == 200
    body = created.json()
    assert body["code"] == 1
    assert body["data"]["param"] == "json-param"

    queried = gateway.post(
        "/pay/getOrder",
        json={"orderId": body["data"]["orderId"]},
    )
    assert queried.status_code == 200
    result = queried.json()
    assert result["code"] == 1
    assert result["data"]["param"] == "json-param"
    assert result["data"]["returnUrl"] == ""


def test_interface_rejects_invalid_json_params_without_creating_order(gateway, data):
    pay_id = "JSON-BAD-1"
    payload = {
        "mid": data["mid"],
        "payId": pay_id,
        "param": "",
        "type": "1",
        "price": "1.00",
        "sign": sign_params(data["mid"], pay_id, "", "1", "1.00", data["key"]),
    }

    numeric = gateway.post("/pay/createOrder", json={**payload, "price": 1.0})
    assert numeric.json()["code"] == -1
    assert "字符串" in numeric.json()["msg"]

    duplicated_across = gateway.post(
        "/pay/createOrder",
        params={"mid": data["mid"]},
        json=payload,
    )
    assert duplicated_across.json()["code"] == -1
    assert "重复" in duplicated_across.json()["msg"]

    duplicated_body = gateway.post(
        "/pay/createOrder",
        content='{"mid": "1", "mid": "2"}',
        headers={"Content-Type": "application/json"},
    )
    assert duplicated_body.json()["code"] == -1
    assert "重复" in duplicated_body.json()["msg"]

    malformed = gateway.post(
        "/pay/createOrder",
        content='{"mid":',
        headers={"Content-Type": "application/json"},
    )
    assert malformed.json()["code"] == -1

    unsupported = gateway.post(
        "/pay/createOrder",
        content="mid=1&payId=x",
        headers={"Content-Type": "text/plain"},
    )
    assert unsupported.json()["code"] == -1
    assert "表单或 JSON" in unsupported.json()["msg"]

    created = gateway.post("/pay/createOrder", json=payload)
    assert created.json()["code"] == 1


def test_removed_interface_paths_are_not_registered(gateway):
    for path in (
        "/createOrder",
        "/getOrder",
        "/checkOrder",
        "/pay/checkOrder",
        "/pay/payinfo",
        "/getpayurl",
    ):
        assert gateway.get(path).status_code == 404, path
    assert gateway.post("/createOrder").status_code == 404
    assert gateway.post("/pay/checkOrder").status_code == 404
