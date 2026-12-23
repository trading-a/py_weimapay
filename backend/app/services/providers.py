from __future__ import annotations

import json

from app.core.errors import bad_request


class PaymentProvider:
    """渠道能力边界。正式渠道接入时实现同一组操作并补充回调验签。"""

    name = "test"

    def create_payment(self, payment, attempt, channel: dict) -> dict:  # noqa: ANN001
        raise NotImplementedError

    def cancel_payment(self, payment, attempt) -> bool:  # noqa: ANN001
        raise NotImplementedError

    def refund(self, payment, refund) -> tuple[bool, str | None, str]:  # noqa: ANN001
        raise NotImplementedError


class TestProvider(PaymentProvider):
    name = "test"

    def create_payment(self, payment, attempt, channel: dict) -> dict:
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


PROVIDERS: dict[str, PaymentProvider] = {"test": TestProvider()}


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

