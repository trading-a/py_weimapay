from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any, NoReturn

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import alembic.command
import alembic.config
from sqlalchemy.engine import make_url

from admin_framework.core.config import BACKEND_DIR as CONFIG_BACKEND_DIR
from admin_framework.core.config import get_settings
from admin_framework.db.session import SessionLocal
from admin_framework.services.seed import seed_all


def _create_database() -> None:
    settings = get_settings()
    url = make_url(settings.database.url)
    backend = url.get_backend_name()

    if backend == "sqlite":
        database = url.database or ""
        if database and database != ":memory:":
            path = Path(database)
            if not path.is_absolute():
                path = CONFIG_BACKEND_DIR / path
            path.parent.mkdir(parents=True, exist_ok=True)
        print(f"[init] SQLite 数据库: {database or ':memory:'}")
        return

    database = url.database or ""
    if not re.match(r"^[A-Za-z0-9_]+$", database):
        raise RuntimeError(f"数据库名不合法: {database!r}")

    if backend == "mysql":
        import pymysql

        connection = pymysql.connect(
            host=url.host or "127.0.0.1",
            port=url.port or 3306,
            user=url.username or "root",
            password=url.password or "",
            charset="utf8mb4",
            autocommit=True,
        )
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{database}` "
                    "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
        finally:
            connection.close()
        print(f"[init] MySQL 数据库已就绪: {database}")
        return

    if backend in ("postgresql", "postgres"):
        import psycopg

        connection = psycopg.connect(
            host=url.host or "127.0.0.1",
            port=url.port or 5432,
            user=url.username or "postgres",
            password=url.password or "",
            dbname="postgres",
            autocommit=True,
        )
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM pg_database WHERE datname = %s", (database,)
                )
                if cursor.fetchone() is None:
                    cursor.execute(f'CREATE DATABASE "{database}"')
        finally:
            connection.close()
        print(f"[init] PostgreSQL 数据库已就绪: {database}")
        return

    raise RuntimeError(f"暂不支持的数据库方言: {backend}")


def _abort(message: str) -> NoReturn:
    print(f"[init] 已中止: {message}", file=sys.stderr)
    raise SystemExit(1)


def _confirm(prompt: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        return False
    try:
        return input(prompt).strip().lower() in {"y", "yes", "是"}
    except EOFError:
        return False


def _enforce_safety_guard(args: argparse.Namespace, settings: Any) -> None:
    """生产环境与密码重置属于不可逆操作，必须显式确认后才能继续。"""
    if not settings.app.debug and not args.allow_production:
        _abort(
            "当前配置为生产模式（app.debug=false），拒绝执行数据库初始化。\n"
            "  该命令会覆盖以下内置数据（不会删除业务表）：\n"
            "    - admin 账号：昵称改回“超级管理员”，强制启用并恢复超级管理员身份\n"
            "    - 超级管理员角色：强制启用\n"
            "    - 内置菜单/按钮：名称、路径、图标、排序、显示状态恢复默认，被停用或软删的会重新启用\n"
            "  执行前请先备份数据库；确认无误后追加 --allow-production 重新运行。"
        )

    if not settings.app.debug and args.force_admin_password:
        if not os.environ.get("ADMIN_INITIAL_PASSWORD"):
            _abort(
                "生产模式下使用 --force-admin-password 必须设置 ADMIN_INITIAL_PASSWORD 环境变量。"
            )
        password_source = "ADMIN_INITIAL_PASSWORD 环境变量中的值"
    else:
        password_source = (
            "ADMIN_INITIAL_PASSWORD（未设置时回退为开发默认口令 Admin@123）"
        )

    if args.force_admin_password:
        if not _confirm(
            f"[init] --force-admin-password 会把 admin 密码重置为{password_source}，"
            "现有登录会话将全部失效。继续请手动输入 yes: ",
            args.yes,
        ):
            _abort(
                "未确认重置 admin 密码。如确需重置，请交互输入 yes，"
                "或在命令中追加 --yes（适用于 CI/脚本场景）。"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化数据库（建库 + 迁移 + 种子数据）")
    parser.add_argument(
        "--force-admin-password",
        action="store_true",
        help="重置 admin 密码（开发环境为默认值，生产环境取 ADMIN_INITIAL_PASSWORD）",
    )
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="允许在 app.debug=false 的生产配置下执行（会覆盖内置数据，务必先备份）",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="跳过 --force-admin-password 的交互确认（仍不跳过 --allow-production）",
    )
    args = parser.parse_args()

    settings = get_settings()
    _enforce_safety_guard(args, settings)

    _create_database()

    alembic_cfg = alembic.config.Config(str(CONFIG_BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(CONFIG_BACKEND_DIR / "alembic"))
    alembic.command.upgrade(alembic_cfg, "head")
    print("[init] Alembic 迁移完成")

    with SessionLocal() as db:
        result = seed_all(db, force_admin_password=args.force_admin_password)

    print(
        "[init] 种子数据完成: "
        f"用户={result['admin_username']} "
        f"菜单={result['menus']}"
    )
    if result["admin_created"] and result["admin_password"]:
        print(f"[init] 新建管理员 admin，默认密码: {result['admin_password']}")
    elif result["admin_created"]:
        print("[init] 新建管理员 admin，初始密码来自 ADMIN_INITIAL_PASSWORD（未记录到日志）")
    elif result["admin_password"]:
        print(f"[init] 已重置 admin 密码为: {result['admin_password']}")
    elif args.force_admin_password:
        print("[init] 已重置 admin 密码，新密码来自 ADMIN_INITIAL_PASSWORD（未记录到日志）")
    else:
        print("[init] 已存在的 admin 密码未被修改（使用 --force-admin-password 可重置）")
    print("[init] 启动平台后端: python -m uvicorn main:app --port 8100")


if __name__ == "__main__":
    main()
