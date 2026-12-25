from __future__ import annotations

import json

from app.core.errors import bad_request


class PaymentProvider:
    """渠道能力边界。正式渠道接入时实现同一组操作并补充回调验签。"""

    name = "test"

    def create_payment(
        self, payment, attempt, channel: dict, context: dict | None = None  # noqa: ANN001
    ) -> dict:
        raise NotImplementedError

    def cancel_payment(self, payment, attempt) -> bool:  # noqa: ANN001
        raise NotImplementedError

    def refund(self, payment, refund) -> tuple[bool, str | None, str]:  # noqa: ANN001
        raise NotImplementedError


class TestProvider(PaymentProvider):
    name = "test"

    def create_payment(
        self, payment, attempt, channel: dict, context: dict | None = None  # noqa: ANN001
    ) -> dict:
        amount_text = f"{payment.amount / 100:.2f}"
        return {
            "kind": "test",
            "message": "测试渠道不会发起真实扣款",
            "channel": channel["code"],
            "amount": amount_text,
            "qr_text": None,
        }

    def cancel_payment(self, payment, attempt) -> bool:
        return True

    def refund(self, payment, refund) -> tuple[bool, str | None, str]:
        return True, f"test_refund_{refund.id}", ""


class PersonalQrProvider(PaymentProvider):
    """旧平台兼容的商户个人收款码：平台只展示商户码，到账由监控端上报确认。"""

    name = "personal_qr"

    def create_payment(
        self, payment, attempt, channel: dict, context: dict | None = None  # noqa: ANN001
    ) -> dict:
        qrcode = (context or {}).get("qrcode")
        if not isinstance(qrcode, dict) or not str(qrcode.get("content") or "").strip():
            raise bad_request("未配置可用收款二维码")
        return {
            "kind": "personal_qr",
            "channel": channel["code"],
            "channel_type": channel.get("channel_type"),
            "amount": f"{payment.amount / 100:.2f}",
            "order_amount": f"{payment.order_amount / 100:.2f}",
            "qr_id": qrcode["public_id"],
            "qr_name": qrcode.get("name") or "",
            "mode": qrcode.get("amount_mode") or "any",
            "content": str(qrcode["content"]).strip(),
            "message": "请使用对应支付 App 扫描商户收款码并支付页面显示的准确金额",
        }

    def cancel_payment(self, payment, attempt) -> bool:  # noqa: ANN001
        # 个人收款码没有可远程撤销的渠道单，本地关闭即可。
        return True

    def refund(self, payment, refund) -> tuple[bool, str | None, str]:
        return False, None, "个人收款码不支持在线退款，请线下处理"


PROVIDERS: dict[str, PaymentProvider] = {
    "test": TestProvider(),
    "personal_qr": PersonalQrProvider(),
}


def get_provider(name: str) -> PaymentProvider:
    provider = PROVIDERS.get(name)
    if provider is None:
        raise bad_request("暂不支持该支付渠道")
    return provider


def test_payload(channel: dict) -> str:
    return json.dumps(
        {
            "kind": "test",
            "channel": channel.get("code"),
            "message": "测试渠道不会发起真实扣款",
        },
        ensure_ascii=False,
    )
