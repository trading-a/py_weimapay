from __future__ import annotations

from enum import IntEnum


class MenuType:
    DIR = "M"
    MENU = "C"
    BUTTON = "F"

    LABELS = {DIR: "目录", MENU: "菜单", BUTTON: "按钮"}


class Status(IntEnum):
    DISABLED = 0
    ENABLED = 1


class RevokeReason:
    LOGOUT = "logout"
    FORCE_LOGOUT = "force_logout"
    PASSWORD_CHANGE = "password_change"
    ADMIN_RESET = "admin_reset"
    USER_DISABLED = "user_disabled"
    USER_DELETED = "user_deleted"
    REFRESH_REUSE = "refresh_reuse"


class TokenType:
    ACCESS = "access"
    REFRESH = "refresh"


SUPERADMIN_ROLE_CODE = "super_admin"
ALL_PERMISSIONS = "*:*:*"
ONLINE_WINDOW_MINUTES = 30
LAST_ACTIVE_THROTTLE_SECONDS = 60
