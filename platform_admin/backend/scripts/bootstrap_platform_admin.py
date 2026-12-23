from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select

from admin_framework.core.config import get_settings
from admin_framework.core.constants import SUPERADMIN_ROLE_CODE
from admin_framework.core.security import hash_password
from admin_framework.db.session import SessionLocal
from admin_framework.models.role import Role
from admin_framework.models.user import User


def main() -> None:
    settings = get_settings()
    username = os.environ.get("PLATFORM_ADMIN_USERNAME", "admin@weimapay.local").strip().lower()
    password = os.environ.get("PLATFORM_ADMIN_PASSWORD")
    if not password:
        if not settings.app.debug:
            raise RuntimeError("生产环境必须通过 PLATFORM_ADMIN_PASSWORD 提供平台管理员密码")
        password = "Admin@123456"
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            # 首次初始化时把框架默认 admin 映射为商户门户的平台管理员邮箱。
            user = db.scalar(select(User).where(User.username == "admin"))
        if user is None:
            user = User(username=username, password=hash_password(password), nickname="平台管理员")
            db.add(user)
        user.username = username
        user.email = username
        user.nickname = "平台管理员"
        user.password = hash_password(password)
        user.status = 1
        user.deleted_at = None
        role = db.scalar(select(Role).where(Role.code == SUPERADMIN_ROLE_CODE))
        if role is not None and role not in user.roles:
            user.roles.append(role)
        db.commit()
        print(f"平台管理员账号已就绪：{username}")


if __name__ == "__main__":
    main()

