from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from admin_framework.core.constants import MenuType, Status
from admin_framework.core.exceptions import BusinessError, ConflictError, NotFoundError
from admin_framework.models.associations import role_menu
from admin_framework.models.menu import Menu
from admin_framework.models.user import User
from admin_framework.schemas.menu import MenuCreate, MenuUpdate
from admin_framework.utils.tree import build_tree


def _normalize_permission(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    return cleaned or None


def serialize_menu(menu: Menu) -> dict[str, Any]:
    return {
        "id": menu.id,
        "parent_id": menu.parent_id,
        "name": menu.name,
        "type": menu.type,
        "path": menu.path,
        "component": menu.component,
        "redirect": menu.redirect,
        "icon": menu.icon,
        "permission": menu.permission,
        "sort": menu.sort,
        "visible": menu.visible,
        "status": menu.status,
        "keep_alive": menu.keep_alive,
        "is_builtin": menu.is_builtin,
    }


def list_menus(db: Session) -> list[Menu]:
    return list(
        db.scalars(
            select(Menu)
            .where(Menu.deleted_at.is_(None))
            .order_by(Menu.sort.asc(), Menu.id.asc())
        ).all()
    )


def get_menu_tree(db: Session, include_buttons: bool = True) -> list[dict]:
    menus = list_menus(db)
    if not include_buttons:
        menus = [menu for menu in menus if menu.type != MenuType.BUTTON]
    return build_tree([serialize_menu(menu) for menu in menus])


def get_menu_or_404(db: Session, menu_id: int) -> Menu:
    menu = db.get(Menu, menu_id)
    if menu is None or menu.deleted_at is not None:
        raise NotFoundError("菜单不存在")
    return menu


def _validate_parent(db: Session, parent_id: int | None, menu_id: int | None = None) -> Menu | None:
    if parent_id is None:
        return None
    parent = get_menu_or_404(db, parent_id)
    if parent.type == MenuType.BUTTON:
        raise BusinessError("按钮不能作为上级菜单")
    if menu_id is not None:
        cursor: Menu | None = parent
        while cursor is not None:
            if cursor.id == menu_id:
                raise BusinessError("上级菜单不能是自身或其子级")
            cursor = db.get(Menu, cursor.parent_id) if cursor.parent_id else None
    return parent


def _validate_type_fields(
    db: Session,
    menu_id: int | None,
    menu_type: str,
    path: str | None,
    component: str | None,
    permission: str | None,
) -> None:
    if menu_type == MenuType.MENU and (not (path or "").strip() or not (component or "").strip()):
        raise BusinessError("菜单类型必须填写路由路径和前端组件")
    if menu_type == MenuType.BUTTON:
        if not permission:
            raise BusinessError("按钮类型必须填写权限编码")
        if menu_id is not None:
            child = db.scalar(
                select(Menu.id)
                .where(Menu.parent_id == menu_id, Menu.deleted_at.is_(None))
                .limit(1)
            )
            if child:
                raise BusinessError("存在子节点的菜单不能改为按钮")


def create_menu(db: Session, payload: MenuCreate) -> dict:
    _validate_parent(db, payload.parent_id)
    permission = _normalize_permission(payload.permission)
    name = payload.name.strip()
    if not name:
        raise BusinessError("菜单名称不能为空")
    _validate_type_fields(
        db, None, payload.type, payload.path, payload.component, permission
    )
    if permission and db.scalar(select(Menu.id).where(Menu.permission == permission)):
        raise ConflictError("权限标识已存在")

    menu = Menu(
        parent_id=payload.parent_id,
        name=name,
        type=payload.type,
        path=payload.path,
        component=payload.component,
        redirect=payload.redirect,
        icon=payload.icon,
        permission=permission,
        sort=payload.sort,
        visible=payload.visible,
        status=payload.status,
        keep_alive=payload.keep_alive,
    )
    db.add(menu)
    db.commit()
    db.refresh(menu)
    return serialize_menu(menu)


def update_menu(db: Session, menu_id: int, payload: MenuUpdate) -> dict:
    menu = get_menu_or_404(db, menu_id)
    data = payload.model_dump(exclude_unset=True)
    if "parent_id" in data:
        _validate_parent(db, data["parent_id"], menu_id)
    if "permission" in data:
        permission = _normalize_permission(data["permission"])
        if permission:
            exists = db.scalar(
                select(Menu.id).where(Menu.permission == permission, Menu.id != menu_id)
            )
            if exists:
                raise ConflictError("权限标识已存在")
        data["permission"] = permission
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
        if not data["name"]:
            raise BusinessError("菜单名称不能为空")

    _validate_type_fields(
        db,
        menu_id,
        data.get("type", menu.type),
        data.get("path", menu.path),
        data.get("component", menu.component),
        data.get("permission", menu.permission),
    )
    for field, value in data.items():
        setattr(menu, field, value)
    db.commit()
    db.refresh(menu)
    return serialize_menu(menu)


def delete_menu(db: Session, menu_id: int) -> None:
    menu = get_menu_or_404(db, menu_id)
    if menu.is_builtin:
        raise BusinessError("内置菜单不能删除")
    child = db.scalar(
        select(Menu.id).where(Menu.parent_id == menu_id, Menu.deleted_at.is_(None)).limit(1)
    )
    if child:
        raise BusinessError("存在子菜单，无法删除")
    db.execute(delete(role_menu).where(role_menu.c.menu_id == menu_id))
    menu.deleted_at = datetime.now()
    db.commit()


def get_role_menu_ids(db: Session, role_id: int) -> list[int]:
    return list(
        db.scalars(select(role_menu.c.menu_id).where(role_menu.c.role_id == role_id)).all()
    )


def _serialize_route(menu: Menu) -> dict[str, Any]:
    return {
        "id": menu.id,
        "parent_id": menu.parent_id,
        "name": menu.name,
        "path": menu.path,
        "component": menu.component,
        "redirect": menu.redirect,
        "icon": menu.icon,
        "visible": menu.visible,
        "keep_alive": menu.keep_alive,
        "sort": menu.sort,
    }


def build_user_routes(db: Session, user: User) -> list[dict]:
    all_menus = [
        menu
        for menu in list_menus(db)
        if menu.status == Status.ENABLED and menu.type in (MenuType.DIR, MenuType.MENU)
    ]
    menu_map = {menu.id: menu for menu in all_menus}

    if user.is_superadmin:
        selected = set(menu_map)
    else:
        from admin_framework.models.associations import user_role
        from admin_framework.models.role import Role

        rows = db.scalars(
            select(role_menu.c.menu_id)
            .join(user_role, user_role.c.role_id == role_menu.c.role_id)
            .join(Role, Role.id == user_role.c.role_id)
            .where(
                user_role.c.user_id == user.id,
                Role.status == Status.ENABLED,
                Role.deleted_at.is_(None),
            )
        ).all()
        selected = {int(menu_id) for menu_id in rows}

        # Include ancestors so a role can grant only leaf menus.
        cursor_ids = set(selected)
        while cursor_ids:
            next_ids: set[int] = set()
            for menu_id in cursor_ids:
                menu = menu_map.get(menu_id)
                if menu is not None and menu.parent_id and menu.parent_id in menu_map:
                    if menu.parent_id not in selected:
                        selected.add(menu.parent_id)
                        next_ids.add(menu.parent_id)
            cursor_ids = next_ids

    selected_menus = [menu_map[menu_id] for menu_id in selected if menu_id in menu_map]
    return build_tree([_serialize_route(menu) for menu in selected_menus])
