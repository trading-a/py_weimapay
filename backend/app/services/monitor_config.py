from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from urllib.parse import urlsplit

import qrcode

from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.core.errors import conflict
from app.models import MerchantApp


@dataclass(frozen=True)
class MonitorConfig:
    gateway_host: str
    config_string: str
    qr_data_url: str


def _gateway_host() -> str:
    raw_url = get_settings().gateway_public_url.strip()
    parts = urlsplit(raw_url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise conflict("网关公开地址配置不正确，请设置完整的 http/https 地址")
    if parts.username or parts.password:
        raise conflict("网关公开地址不能包含用户名或密码")
    if parts.path not in {"", "/"} or parts.query or parts.fragment:
        raise conflict("网关公开地址必须是站点根地址，不能带路径、查询参数或片段")
    try:
        hostname = parts.hostname
        port = parts.port
    except ValueError as exc:
        raise conflict("网关公开地址的端口配置不正确") from exc
    if hostname in {"127.0.0.1", "0.0.0.0", "::1", "localhost"}:
        raise conflict("网关公开地址是本机地址，挂机手机无法访问，请设置 WM_GATEWAY_PUBLIC_URL")
    host = f"[{hostname}]" if ":" in hostname else hostname
    if port is not None:
        host += f":{port}"
    return host


def build_monitor_config(app: MerchantApp) -> MonitorConfig:
    if not app.legacy_mid or not app.legacy_key_enc:
        raise conflict("请先配置旧版接入号和通信密钥")
    host = _gateway_host()
    key = decrypt_secret(app.legacy_key_enc)
    text = f"{host}/{key}/{app.legacy_mid}"
    image = qrcode.make(text)
    output = io.BytesIO()
    image.save(output, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")
    return MonitorConfig(gateway_host=host, config_string=text, qr_data_url=data_url)
