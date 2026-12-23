from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlsplit

from app.core.config import get_settings
from app.core.errors import bad_request

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def parse_list(value: str | list[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        raw = value
    else:
        raw = re.split(r"[\s,，]+", value.strip())
    result: list[str] = []
    for item in raw:
        cleaned = str(item).strip().lower()
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def normalize_domains(value: str | list[str] | None) -> list[str]:
    domains = parse_list(value)
    for domain in domains:
        try:
            ipaddress.ip_address(domain)
            valid = True
        except ValueError:
            valid = bool(DOMAIN_RE.match(domain)) and domain != "localhost"
        if not valid:
            raise bad_request(f"回调域名格式不正确：{domain}")
    return domains


def host_allowed(host: str, domains: list[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def _host_is_private(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_private or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_callback_url(
    url: str,
    allowed_domains: list[str],
    *,
    require_https: bool = False,
    allow_empty: bool = True,
) -> str:
    url = (url or "").strip()
    if not url:
        if allow_empty:
            return ""
        raise bad_request("回调地址不能为空")
    parsed = urlsplit(url)
    if parsed.username or parsed.password:
        raise bad_request("回调地址不能包含登录凭据")
    if parsed.scheme not in {"http", "https"}:
        raise bad_request("回调地址只支持 http 或 https")
    if require_https and parsed.scheme != "https":
        raise bad_request("该回调地址必须使用 HTTPS")
    host = (parsed.hostname or "").lower()
    if not host:
        raise bad_request("回调地址缺少域名")
    if not allowed_domains or not host_allowed(host, allowed_domains):
        raise bad_request("回调地址不在应用已登记的域名范围内")
    if _host_is_private(host) and not get_settings().allow_private_callbacks:
        raise bad_request("生产环境不允许向内网或本机地址发送通知")
    if parsed.fragment:
        raise bad_request("回调地址不能包含片段标识")
    return url


def assert_outbound_resolves_public(url: str) -> None:
    """发送前再次检查解析结果，降低登记后改 DNS 指向内网的风险。"""
    settings = get_settings()
    if settings.allow_private_callbacks:
        return
    parsed = urlsplit(url)
    host = parsed.hostname
    if not host:
        raise ValueError("missing host")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except OSError as exc:
        raise ValueError(f"域名无法解析：{host}") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
            raise ValueError("通知地址解析到内网或保留地址")
