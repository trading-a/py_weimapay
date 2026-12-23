from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from admin_framework.core.constants import SUPERADMIN_ROLE_CODE, Status
from admin_framework.core.deps import AuthContext
from admin_framework.core.exceptions import BusinessError, ConflictError, ForbiddenError, NotFoundError
from admin_framework.models.associations import role_menu, user_role
from admin_framework.models.menu import Menu
from admin_framework.models.role import Role
from admin_framework.schemas.role import RoleCreate, RoleUpdate
from admin_framework.utils.pagination import paginate

_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_:-]{1,49}$")


def serialize_role(role: Role, user_count: int = 0) -> dict[str, Any]:
    return {
        "id": role.id,
        "name": role.name,
        "code": role.code,
        "sort": role.sort,
        "status": role.status,
        "is_builtin": role.is_builtin,
        "remark": role.remark,
        "created_at": role.created_at,
        "user_count": user_count,
    }


def get_role_or_404(db: Session, role_id: int) -> Role:
    role = db.get(Role, role_id)
    if role is None or role.deleted_at is not None:
        raise NotFoundError("角色不存在")
    return role


def _normalize_code(code: str) -> str:
    normalized = code.strip().lower()
    if not _CODE_PATTERN.match(normalized):
        raise BusinessError("角色编码需以小写字母开头，仅包含小写字母、数字、_、:、-")
    return normalized


def _count_users(db: Session, role_ids: list[int]) -> dict[int, int]:
    if not role_ids:
        return {}
    rows = db.execute(
        select(user_role.c.role_id, func.count())
        .where(user_role.c.role_id.in_(role_ids))
        .group_by(user_role.c.role_id)
    ).all()
    return {int(role_id): int(count) for role_id, count in rows}


def _role_permissions(role: Role) -> set[str]:
    return {
        menu.permission
        for menu in role.menus
        if menu.status == Status.ENABLED and menu.deleted_at is None and menu.permission
    }


def _allowed_menu_ids(auth: AuthContext) -> set[int]:
    return {
        menu.id
        for role in auth.roles
        for menu in role.menus
        if menu.status == Status.ENABLED and menu.deleted_at is None
    }


def can_assign_role(auth: AuthContext, role: Role) -> bool:
    if auth.is_superadmin:
        return True
    if role.code == SUPERADMIN_ROLE_CODE:
        return False
    return _role_permissions(role).issubset(auth.permissions)


def list_roles(
    db: Session,
    page: int,
    page_size: int,
    name: str | None = None,
    code: str | None = None,
    status: int | None = None,
) -> tuple[list[dict], int]:
    stmt = select(Role).where(Role.deleted_at.is_(None))
    if name:
        stmt = stmt.where(Role.name.ilike(f"%{name.strip()}%"))
    if code:
        stmt = stmt.where(Role.code.ilike(f"%{code.strip().lower()}%"))
    if status is not None:
        stmt = stmt.where(Role.status == status)
    stmt = stmt.order_by(Role.sort.asc(), Role.id.asc())
    roles, total = paginate(db, stmt, page, page_size)
    counts = _count_users(db, [role.id for role in roles])
    return [serialize_role(role, counts.get(role.id, 0)) for role in roles], total


def create_role(db: Session, auth: AuthContext, payload: RoleCreate) -> dict:
    code = _normalize_code(payload.code)
    name = payload.name.strip()
    if not name:
        raise BusinessError("角色名称不能为空")
    if code == SUPERADMIN_ROLE_CODE and not auth.is_superadmin:
        raise ForbiddenError("无权创建超级管理员角色")
    if db.scalar(select(Role.id).where(Role.code == code)):
        raise ConflictError("角色编码已存在")
    role = Role(
        name=name,
        code=code,
        sort=payload.sort,
        status=payload.status,
        remark=payload.remark,
        is_builtin=False,
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    return serialize_role(role)


def update_role(db: Session, auth: AuthContext, role_id: int, payload: RoleUpdate) -> dict:
    role = get_role_or_404(db, role_id)
    data = payload.model_dump(exclude_unset=True)
    if role.is_builtin and not auth.is_superadmin:
        raise ForbiddenError("内置角色不能修改")
    if "code" in data and data["code"] is not None:
        code = _normalize_code(data["code"])
        if role.is_builtin and code != role.code:
            raise BusinessError("内置角色编码不能修改")
        if db.scalar(select(Role.id).where(Role.code == code, Role.id != role_id)):
            raise ConflictError("角色编码已存在")
        data["code"] = code
    if "name" in data and data["name"] is not None:
        data["name"] = data["name"].strip()
        if not data["name"]:
            raise BusinessError("角色名称不能为空")
    for field, value in data.items():
        setattr(role, field, value)
    db.commit()
    db.refresh(role)
    counts = _count_users(db, [role.id])
    return serialize_role(role, counts.get(role.id, 0))


def delete_role(db: Session, role_id: int) -> None:
    role = get_role_or_404(db, role_id)
    if role.is_builtin or role.code == SUPERADMIN_ROLE_CODE:
        raise BusinessError("内置角色不能删除")
    if _count_users(db, [role_id]).get(role_id, 0):
        raise BusinessError("角色已分配给用户，无法删除")
    db.execute(delete(role_menu).where(role_menu.c.role_id == role_id))
    role.deleted_at = datetime.now()
    db.commit()


def get_role_menu_ids(db: Session, role_id: int) -> list[int]:
    get_role_or_404(db, role_id)
    return [
        int(item)
        for item in db.scalars(
            select(role_menu.c.menu_id).where(role_menu.c.role_id == role_id)
        ).all()
    ]


def set_role_menus(db: Session, auth: AuthContext, role_id: int, menu_ids: list[int]) -> None:
    role = get_role_or_404(db, role_id)
    if role.is_builtin and not auth.is_superadmin:
        raise ForbiddenError("内置角色权限不能修改")
    unique_ids = sorted({int(item) for item in menu_ids})
    if not auth.is_superadmin and not set(unique_ids).issubset(_allowed_menu_ids(auth)):
        raise ForbiddenError("不能分配本人未拥有的菜单或按钮权限")
    if unique_ids:
        existing = set(
            int(item)
            for item in db.scalars(
                select(Menu.id).where(Menu.id.in_(unique_ids), Menu.deleted_at.is_(None))
            ).all()
        )
        missing = set(unique_ids) - existing
        if missing:
            raise BusinessError(f"菜单不存在: {sorted(missing)}")
    db.execute(delete(role_menu).where(role_menu.c.role_id == role_id))
    if unique_ids:
        db.execute(
            insert(role_menu),
            [{"role_id": role_id, "menu_id": menu_id} for menu_id in unique_ids],
        )
    db.commit()


def role_options(db: Session, auth: AuthContext) -> list[dict]:
    roles = db.scalars(
        select(Role)
        .where(Role.deleted_at.is_(None), Role.status == Status.ENABLED)
        .order_by(Role.sort.asc(), Role.id.asc())
    ).all()
    return [
        {"id": role.id, "name": role.name, "code": role.code}
        for role in roles
        if can_assign_role(auth, role)
    ]
