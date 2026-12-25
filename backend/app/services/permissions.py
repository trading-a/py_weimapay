from __future__ import annotations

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

PLATFORM_ROLE_LABELS = {"admin": "平台管理员", "operator": "运营审核", "auditor": "只读审计"}


def permissions_for(platform_role: str | None) -> set[str]:
    if not platform_role:
        return set()
    return set(PLATFORM_ROLE_PERMISSIONS.get(platform_role, set()))


def has_permission(platform_role: str | None, permission: str) -> bool:
    return permission in permissions_for(platform_role)
