from __future__ import annotations

from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import AppError


def gateway_request(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    timeout: float = 5.0,
) -> dict[str, Any]:
    settings = get_settings()
    url = settings.gateway_internal_url.rstrip("/") + path
    try:
        with httpx.Client(
            timeout=httpx.Timeout(timeout, connect=min(2.0, timeout)),
            trust_env=False,
        ) as client:
            response = client.request(
                method,
                url,
                json=payload,
                headers={"X-Service-Token": settings.service_token},
            )
    except httpx.HTTPError as exc:
        raise AppError(503, "GATEWAY_UNAVAILABLE", "支付网关暂时不可用，请稍后重试") from exc
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code >= 400:
        detail = body.get("detail") or body.get("message") or "网关操作失败"
        if isinstance(detail, list):
            detail = "请求参数不正确"
        raise AppError(
            response.status_code if response.status_code < 500 else 502,
            "GATEWAY_OPERATION_FAILED",
            str(detail),
        )
    return body

