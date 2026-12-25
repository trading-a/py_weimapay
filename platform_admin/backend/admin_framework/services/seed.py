from __future__ import annotations

import os
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from admin_framework.core.config import get_settings
from admin_framework.core.constants import SUPERADMIN_ROLE_CODE, MenuType, Status
from admin_framework.core.security import hash_password
from admin_framework.models.associations import role_menu
from admin_framework.models.menu import Menu
from admin_framework.models.role import Role
from admin_framework.models.user import User

DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "Admin@123"

# 支付平台保留平台运营、员工/角色/菜单、系统参数和登录/操作日志。
# 示例、部门、数据范围和字典已从平台后台彻底移除。
MENU_SEED: list[dict[str, Any]] = [
    {
        "name": "系统管理",
        "type": MenuType.DIR,
        "path": "/system",
        "icon": "Setting",
        "sort": 20,
        "children": [
            {
                "name": "用户管理",
                "type": MenuType.MENU,
                "path": "/system/user",
                "component": "system/user/index",
                "icon": "User",
                "permission": "system:user:list",
                "sort": 1,
                "buttons": [
                    ("新增用户", "system:user:add"),
                    ("修改用户", "system:user:edit"),
                    ("删除用户", "system:user:delete"),
                    ("重置密码", "system:user:resetPwd"),
                    ("状态切换", "system:user:changeStatus"),
                    ("分配角色", "system:user:assignRole"),
                ],
            },
            {
                "name": "角色管理",
                "type": MenuType.MENU,
                "path": "/system/role",
                "component": "system/role/index",
                "icon": "UserFilled",
                "permission": "system:role:list",
                "sort": 2,
                "buttons": [
                    ("新增角色", "system:role:add"),
                    ("修改角色", "system:role:edit"),
                    ("删除角色", "system:role:delete"),
                    ("分配菜单", "system:role:assignMenu"),
                ],
            },
            {
                "name": "菜单管理",
                "type": MenuType.MENU,
                "path": "/system/menu",
                "component": "system/menu/index",
                "icon": "Menu",
                "permission": "system:menu:list",
                "sort": 3,
                "buttons": [
                    ("新增菜单", "system:menu:add"),
                    ("修改菜单", "system:menu:edit"),
                    ("删除菜单", "system:menu:delete"),
                ],
            },
            {
                "name": "参数设置",
                "type": MenuType.MENU,
                "path": "/system/config",
                "component": "system/config/index",
                "icon": "Tools",
                "permission": "system:config:list",
                "sort": 4,
                "buttons": [
                    ("新增参数", "system:config:add"),
                    ("修改参数", "system:config:edit"),
                    ("删除参数", "system:config:delete"),
                ],
            },
        ],
    },
    {
        "name": "系统监控",
        "type": MenuType.DIR,
        "path": "/monitor",
        "icon": "Monitor",
        "sort": 30,
        "children": [
            {
                "name": "操作日志",
                "type": MenuType.MENU,
                "path": "/monitor/oper-log",
                "component": "monitor/oper-log/index",
                "icon": "Document",
                "permission": "monitor:operlog:list",
                "sort": 1,
                "buttons": [("删除日志", "monitor:operlog:delete")],
            },
            {
                "name": "登录日志",
                "type": MenuType.MENU,
                "path": "/monitor/login-log",
                "component": "monitor/login-log/index",
                "icon": "Key",
                "permission": "monitor:loginlog:list",
                "sort": 2,
                "buttons": [("删除日志", "monitor:loginlog:delete")],
            },
            {
                "name": "在线用户",
                "type": MenuType.MENU,
                "path": "/monitor/online",
                "component": "monitor/online/index",
                "icon": "Connection",
                "permission": "monitor:online:list",
                "sort": 3,
                "buttons": [("强制下线", "monitor:online:forceLogout")],
            },
        ],
    },
]


def _upsert_menu(db: Session, payload: dict[str, Any], parent_id: int | None) -> Menu:
    permission = payload.get("permission")
    menu: Menu | None = None
    if permission:
        menu = db.scalar(select(Menu).where(Menu.permission == permission))
    if menu is None:
        menu = db.scalar(
            select(Menu).where(
                Menu.parent_id == parent_id,
                Menu.path == payload.get("path"),
                Menu.type == payload["type"],
            )
        )
    if menu is None:
        menu = Menu(parent_id=parent_id)
        db.add(menu)
    menu.parent_id = parent_id
    menu.name = payload["name"]
    menu.type = payload["type"]
    menu.path = payload.get("path")
    menu.component = payload.get("component")
    menu.redirect = payload.get("redirect")
    menu.icon = payload.get("icon")
    menu.permission = permission
    menu.sort = payload.get("sort", 0)
    menu.visible = True
    menu.status = Status.ENABLED
    menu.keep_alive = True
    menu.is_builtin = True
    menu.deleted_at = None
    db.flush()
    return menu


def _upsert_menus(db: Session, nodes: list[dict[str, Any]], parent_id: int | None = None) -> set[int]:
    menu_ids: set[int] = set()
    for node in nodes:
        menu = _upsert_menu(db, node, parent_id)
        menu_ids.add(menu.id)
        if node.get("children"):
            menu_ids |= _upsert_menus(db, node["children"], menu.id)
        for index, (name, permission) in enumerate(node.get("buttons", []), start=1):
            button = db.scalar(select(Menu).where(Menu.permission == permission))
            if button is None:
                button = Menu(
                    parent_id=menu.id,
                    name=name,
                    type=MenuType.BUTTON,
                    permission=permission,
                    sort=index,
                )
                db.add(button)
            button.parent_id = menu.id
            button.name = name
            button.type = MenuType.BUTTON
            button.permission = permission
            button.sort = index
            button.visible = True
            button.status = Status.ENABLED
            button.is_builtin = True
            button.deleted_at = None
            db.flush()
            menu_ids.add(button.id)
    return menu_ids


def _upsert_role(db: Session) -> Role:
    role = db.scalar(select(Role).where(Role.code == SUPERADMIN_ROLE_CODE))
    if role is None:
        role = Role(
            code=SUPERADMIN_ROLE_CODE,
            name="超级管理员",
            sort=0,
            status=Status.ENABLED,
            is_builtin=True,
            remark="拥有全部权限",
        )
        db.add(role)
        db.flush()
    else:
        role.name = "超级管理员"
        role.sort = 0
        role.status = Status.ENABLED
        role.is_builtin = True
        role.remark = "拥有全部权限"
        role.deleted_at = None
    return role


def _upsert_admin(
    db: Session,
    role: Role,
    force_password: bool,
    admin_password: str | None,
) -> tuple[User, bool]:
    user = db.scalar(select(User).where(User.username == DEFAULT_ADMIN_USERNAME))
    created = user is None
    if (created or force_password) and not admin_password:
        raise RuntimeError("生产环境必须通过 ADMIN_INITIAL_PASSWORD 提供管理员初始密码")
    if user is None:
        user = User(
            username=DEFAULT_ADMIN_USERNAME,
            password=hash_password(admin_password or ""),
            nickname="超级管理员",
        )
        db.add(user)
        db.flush()
    elif force_password:
        user.password = hash_password(admin_password or "")
    user.nickname = "超级管理员"
    user.status = Status.ENABLED
    user.is_superadmin = True
    user.deleted_at = None
    if role not in user.roles:
        user.roles.append(role)
    return user, created


def seed_all(
    db: Session,
    force_admin_password: bool = False,
    admin_password: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    admin_password = admin_password or os.environ.get("ADMIN_INITIAL_PASSWORD")
    if admin_password is None and settings.app.debug:
        admin_password = DEFAULT_ADMIN_PASSWORD
    is_debug_default = settings.app.debug and admin_password == DEFAULT_ADMIN_PASSWORD
    if (
        admin_password is not None
        and not is_debug_default
        and len(admin_password) < settings.security.password_min_length
    ):
        raise RuntimeError("管理员初始密码长度低于 security.password_min_length")
    role = _upsert_role(db)
    admin, admin_created = _upsert_admin(
        db, role, force_admin_password, admin_password
    )
    menu_ids = _upsert_menus(db, MENU_SEED)
    db.flush()
    existing = set(
        int(item)
        for item in db.scalars(
            select(role_menu.c.menu_id).where(role_menu.c.role_id == role.id)
        ).all()
    )
    missing = sorted(menu_ids - existing)
    if missing:
        db.execute(
            insert(role_menu),
            [{"role_id": role.id, "menu_id": menu_id} for menu_id in missing],
        )
    db.commit()
    return {
        "role_id": role.id,
        "user_id": admin.id,
        "menus": len(menu_ids),
        "admin_username": DEFAULT_ADMIN_USERNAME,
        "admin_created": admin_created,
        "admin_password": (
            DEFAULT_ADMIN_PASSWORD
            if (
                settings.app.debug
                and admin_password == DEFAULT_ADMIN_PASSWORD
                and (admin_created or force_admin_password)
            )
            else None
        ),
    }
