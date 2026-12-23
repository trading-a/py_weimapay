from __future__ import annotations

import re

from admin_framework.core.exceptions import BusinessError

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def normalize_email(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if not normalized:
        return None
    if len(normalized) > 100 or not _EMAIL_PATTERN.fullmatch(normalized):
        raise BusinessError("邮箱格式不正确")
    return normalized
