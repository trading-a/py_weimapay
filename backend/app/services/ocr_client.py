from __future__ import annotations

import httpx

from app.core.config import get_settings


def recognize_image(image_bytes: bytes, filename: str = "qrcode.png") -> dict:
    """调用独立 OCR 服务；不可用时返回空结果，不阻塞二维码保存。"""
    settings = get_settings()
    headers = {}
    if settings.ocr_service_token:
        headers["X-OCR-Token"] = settings.ocr_service_token
    url = settings.ocr_service_url.rstrip("/") + "/ocr/recognize"
    try:
        with httpx.Client(timeout=httpx.Timeout(90.0, connect=2.0), trust_env=False) as client:
            response = client.post(
                url,
                files={"file": (filename, image_bytes, "image/png")},
                headers=headers,
            )
        body = response.json()
    except Exception as exc:  # noqa: BLE001 - OCR 是可选辅助服务
        return {
            "available": False,
            "recognized": False,
            "decoded_text": "",
            "ocr_text": "",
            "lines": [],
            "warning": f"OCR 服务暂不可用（{type(exc).__name__}），可手动填写内容或稍后重试",
        }
    if response.status_code >= 400 or body.get("code") != 200 or not isinstance(body.get("data"), dict):
        return {
            "available": True,
            "recognized": False,
            "decoded_text": "",
            "ocr_text": "",
            "lines": [],
            "warning": "OCR 未识别到内容，可手动填写或重试",
        }
    data = body["data"]
    decoded = str(data.get("decoded_text") or "")
    text = str(data.get("text") or "")
    return {
        "available": True,
        "recognized": bool(decoded or text),
        "decoded_text": decoded,
        "ocr_text": text,
        "lines": data.get("lines") or [],
        "warning": "",
    }

