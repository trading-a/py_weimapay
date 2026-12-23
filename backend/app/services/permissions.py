from __future__ import annotations

MERCHANT_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "owner": {
        "merchant:stats:read",
        "merchant:payments:read",
        "merchant:refunds:read",
        "merchant:refunds:create",
        "merchant:apps:read",
        "merchant:apps:manage",
        "merchant:members:read",
        "merchant:members:manage",
        "merchant:notifications:read",
        "merchant:notifications:resend",
        "merchant:settings:manage",
        "merchant:qrcodes:read",
        "merchant:qrcodes:manage",
    },
    "finance": {
        "merchant:stats:read",
        "merchant:payments:read",
        "merchant:refunds:read",
        "merchant:refunds:create",
        "merchant:notifications:read",
        "merchant:notifications:resend",
        "merchant:qrcodes:read",
    },
    "developer": {
        "merchant:stats:read",
        "merchant:payments:read",
        "merchant:refunds:read",
        "merchant:apps:read",
        "merchant:apps:manage",
        "merchant:notifications:read",
        "merchant:notifications:resend",
        "merchant:qrcodes:read",
        "merchant:qrcodes:manage",
    },
    "viewer": {
        "merchant:stats:read",
        "merchant:payments:read",
        "merchant:refunds:read",
        "merchant:apps:read",
        "merchant:members:read",
        "merchant:notifications:read",
        "merchant:qrcodes:read",
    },
}

PLATFORM_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {
        "platform:dashboard:read",
        "platform:merchants:read",
        "platform:merchants:review",
        "platform:channels:read",
        "platform:channels:manage",
        "platform:payments:read",
        "platform:refunds:read",
        "platform:refunds:create",
        "platform:notifications:read",
        "platform:notifications:resend",
        "platform:audit:read",
        "platform:apps:read",
        "platform:qrcodes:read",
        "platform:qrcodes:manage",
    },
    "operator": {
        "platform:dashboard:read",
        "platform:merchants:read",
        "platform:merchants:review",
        "platform:channels:read",
        "platform:channels:manage",
        "platform:payments:read",
        "platform:refunds:read",
        "platform:refunds:create",
        "platform:notifications:read",
        "platform:notifications:resend",
        "platform:audit:read",
        "platform:apps:read",
        "platform:qrcodes:read",
        "platform:qrcodes:manage",
    },
    "auditor": {
        "platform:dashboard:read",
        "platform:merchants:read",
        "platform:channels:read",
        "platform:payments:read",
        "platform:refunds:read",
        "platform:notifications:read",
        "platform:audit:read",
        "platform:apps:read",
        "platform:qrcodes:read",
    },
}

MERCHANT_ROLE_LABELS = {
    "owner": "所有者",
    "finance": "财务",
    "developer": "开发者",
    "viewer": "只读成员",
}
PLATFORM_ROLE_LABELS = {"admin": "平台管理员", "operator": "运营审核", "auditor": "只读审计"}


def permissions_for(platform_role: str | None, merchant_role: str | None) -> set[str]:
    result: set[str] = set()
    if platform_role:
        result |= PLATFORM_ROLE_PERMISSIONS.get(platform_role, set())
    if merchant_role:
        result |= MERCHANT_ROLE_PERMISSIONS.get(merchant_role, set())
    return result


def has_permission(platform_role: str | None, merchant_role: str | None, permission: str) -> bool:
    return permission in permissions_for(platform_role, merchant_role)
