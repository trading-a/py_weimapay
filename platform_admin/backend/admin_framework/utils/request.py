from __future__ import annotations

import ipaddress
import re

from starlette.requests import Request

from admin_framework.core.config import get_settings

_BROWSER_PATTERNS = [
    ("Edge", re.compile(r"Edg(?:e|A|iOS)?/([\d.]+)")),
    ("Opera", re.compile(r"OPR/([\d.]+)")),
    ("Chrome", re.compile(r"Chrome/([\d.]+)")),
    ("Firefox", re.compile(r"Firefox/([\d.]+)")),
    ("Safari", re.compile(r"Version/([\d.]+).*Safari")),
]

_OS_PATTERNS = [
    ("Windows", re.compile(r"Windows NT")),
    ("iOS", re.compile(r"(?:iPhone|iPad)")),
    ("macOS", re.compile(r"Mac OS X")),
    ("Android", re.compile(r"Android")),
    ("Linux", re.compile(r"Linux")),
]


def _trusted_client(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    for configured in get_settings().app.trusted_proxies:
        try:
            if address in ipaddress.ip_network(configured, strict=False):
                return True
        except ValueError:
            continue
    return False


def get_client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    client_host = request.client.host if request.client else None
    if not client_host or not _trusted_client(client_host):
        return client_host[:45] if client_host else None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()[:45]
    return client_host[:45]


def get_user_agent(request: Request | None) -> str | None:
    if request is None:
        return None
    return (request.headers.get("user-agent") or "")[:255] or None


def parse_user_agent(user_agent: str | None) -> tuple[str, str]:
    """Return (browser, os) best-effort labels."""
    ua = user_agent or ""
    browser = "未知"
    for label, pattern in _BROWSER_PATTERNS:
        match = pattern.search(ua)
        if match:
            browser = f"{label} {match.group(1)}"
            break
    os_name = "未知"
    for label, pattern in _OS_PATTERNS:
        if pattern.search(ua):
            os_name = label
            break
    return browser[:100], os_name[:100]
