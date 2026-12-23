from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel

SENSITIVE_KEYWORDS = (
    "password",
    "passwd",
    "pwd",
    "token",
    "secret",
    "authorization",
    "cookie",
    "credential",
    "api_key",
    "apikey",
)
_EXCLUDED_ARGUMENTS = {"request", "db", "auth", "current_user", "background_tasks"}
_MAX_BYTES = 4000


def _is_sensitive(key: str) -> bool:
    lowered = key.lower()
    return any(word in lowered for word in SENSITIVE_KEYWORDS)


def sanitize(value: Any, _depth: int = 0) -> Any:
    if _depth > 8:
        return "<truncated>"
    if isinstance(value, BaseModel):
        return sanitize(value.model_dump(), _depth + 1)
    if isinstance(value, dict):
        return {
            key: ("***" if _is_sensitive(str(key)) else sanitize(item, _depth + 1))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [sanitize(item, _depth + 1) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def dump_arguments(kwargs: dict[str, Any]) -> str | None:
    payload = {
        key: value
        for key, value in kwargs.items()
        if key not in _EXCLUDED_ARGUMENTS and not key.startswith("_")
    }
    if not payload:
        return None
    try:
        text = json.dumps(sanitize(payload), ensure_ascii=False, default=str)
    except (TypeError, ValueError, RecursionError):
        text = '"<unserializable>"'
    encoded = text.encode("utf-8")
    if len(encoded) > _MAX_BYTES:
        text = encoded[:_MAX_BYTES].decode("utf-8", errors="ignore") + "...(truncated)"
    return text
