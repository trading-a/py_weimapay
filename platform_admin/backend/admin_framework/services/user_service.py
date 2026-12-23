from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import delete, insert, or_, select
from sqlalchemy.orm import Session

from admin_framework.core.constants import RevokeReason, SUPERADMIN_ROLE_CODE, Status
from admin_framework.core.deps import AuthContext
from admin_framework.core.exceptions import BusinessError, ConflictError, ForbiddenError
from admin_framework.core.security import hash_password
from admin_framework.models.associations import user_role
from admin_framework.models.role import Role
from admin_framework.models.user import User
from admin_framework.schemas.user import UserCreate, UserUpdate
from admin_framework.services.auth_service import get_user_or_404, revoke_user_sessions, validate_password
from admin_framework.utils.pagination import paginate
from admin_framework.utils.validation import normalize_email

_USERNAME_PATTERN = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{1,49}$")


def serialize_user(user: User) -> dict[str, Any]:
    roles = [role for role in user.roles if role.deleted_at is None]
    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "email": user.email,
        "phone": user.phone,
        "gender": user.gender,
        "avatar": user.avatar,
        "status": user.status,
        "is_superadmin": user.is_superadmin,
        "remark": user.remark,
        "last_login_at": user.last_login_at,
        "last_login_ip": user.last_login_ip,
        "created_at": user.created_at,
        "role_ids": [role.id for role in roles],
        "role_names": [role.name for role in roles],
    }


def _normalize_username(username: str) -> str:
    value = username.strip().lower()
    if not _USERNAME_PATTERN.match(value):
        raise BusinessError("用户名需以字母开头，仅包含字母、数字、下划线或短横线，长度 2-50")
    return value


def _validate_email(db: Session, email: str | None, user_id: int | None = None) -> str | None:
    normalized = normalize_email(email)
    if normalized is None:
        return None
    stmt = select(User.id).where(User.email == normalized)
    if user_id is not None:
        stmt = stmt.where(User.id != user_id)
    if db.scalar(stmt):
        raise ConflictError("邮箱已被使用")
    return normalized


def _resolve_roles(db: Session, auth: AuthContext, role_ids: list[int]) -> list[Role]:
    unique_ids = sorted({int(item) for item in role_ids})
    if not unique_ids:
        return []
    roles = list(
        db.scalars(
            select(Role).where(Role.id.in_(unique_ids), Role.deleted_at.is_(None))
        ).all()
    )
    if len(roles) != len(unique_ids):
        raise BusinessError("存在无效的角色")
    if not auth.is_superadmin:
        for role in roles:
            if role.code == SUPERADMIN_ROLE_CODE:
                raise ForbiddenError("无权分配超级管理员角色")
            permissions = {
                menu.permission
                for menu in role.menus
                if menu.status == Status.ENABLED and menu.deleted_at is None and menu.permission
            }
            if not permissions.issubset(auth.permissions):
                raise ForbiddenError("不能分配权限超过本人范围的角色")
    return roles


def _assert_target_editable(auth: AuthContext, target: User) -> None:
    if target.is_superadmin and not auth.is_superadmin:
        raise ForbiddenError("无权操作超级管理员")


def list_users(
    db: Session,
    auth: AuthContext,
    page: int,
    page_size: int,
    username: str | None = None,
    nickname: str | None = None,
    phone: str | None = None,
    status: int | None = None,
) -> tuple[list[dict], int]:
    stmt = select(User).where(User.deleted_at.is_(None))
    if username:
        stmt = stmt.where(User.username.ilike(f"%{username.strip().lower()}%"))
    if nickname:
        stmt = stmt.where(User.nickname.ilike(f"%{nickname.strip()}%"))
    if phone:
        stmt = stmt.where(User.phone.ilike(f"%{phone.strip()}%"))
    if status is not None:
        stmt = stmt.where(User.status == status)
    stmt = stmt.order_by(User.id.desc())
    users, total = paginate(db, stmt, page, page_size)
    return [serialize_user(user) for user in users], total


def get_user_detail(db: Session, auth: AuthContext, user_id: int) -> dict:
    user = get_user_or_404(db, user_id)
    _assert_target_editable(auth, user)
    return serialize_user(user)


def create_user(db: Session, auth: AuthContext, payload: UserCreate) -> dict:
    username = _normalize_username(payload.username)
    nickname = payload.nickname.strip()
    if not nickname:
        raise BusinessError("用户昵称不能为空")
    if db.scalar(select(User.id).where(User.username == username)):
        raise ConflictError("用户名已存在")
    validate_password(payload.password)
    email = _validate_email(db, payload.email)
    if (
        payload.role_ids
        and not auth.is_superadmin
        and "system:user:assignRole" not in auth.permissions
    ):
        raise ForbiddenError("缺少分配角色权限，不能在创建用户时指定角色")
    roles = _resolve_roles(db, auth, payload.role_ids)
    user = User(
        username=username,
        password=hash_password(payload.password),
        nickname=nickname,
        email=email,
        phone=payload.phone,
        gender=payload.gender,
        status=payload.status,
        remark=payload.remark,
        is_superadmin=False,
    )
    user.roles = roles
    db.add(user)
    db.commit()
    db.refresh(user)
    return serialize_user(user)


def update_user(db: Session, auth: AuthContext, user_id: int, payload: UserUpdate) -> dict:
    user = get_user_or_404(db, user_id)
    _assert_target_editable(auth, user)
    data = payload.model_dump(exclude_unset=True)
    if "email" in data:
        data["email"] = _validate_email(db, data["email"], user_id)
    if "nickname" in data and data["nickname"] is not None:
        data["nickname"] = data["nickname"].strip()
        if not data["nickname"]:
            raise BusinessError("用户昵称不能为空")
    if "status" in data and data["status"] == Status.DISABLED:
        if user.id == auth.user.id:
            raise BusinessError("不能停用当前登录账号")
        if user.is_superadmin and not auth.is_superadmin:
            raise ForbiddenError("无权停用超级管理员")
    for field, value in data.items():
        setattr(user, field, value)
    if data.get("status") == Status.DISABLED:
        revoke_user_sessions(db, user.id, RevokeReason.USER_DISABLED)
    db.commit()
    db.refresh(user)
    return serialize_user(user)


def set_user_status(db: Session, auth: AuthContext, user_id: int, status: int) -> dict:
    if status not in (Status.ENABLED, Status.DISABLED):
        raise BusinessError("状态值无效")
    user = get_user_or_404(db, user_id)
    _assert_target_editable(auth, user)
    if status == Status.DISABLED and user.id == auth.user.id:
        raise BusinessError("不能停用当前登录账号")
    user.status = status
    if status == Status.DISABLED:
        revoke_user_sessions(db, user.id, RevokeReason.USER_DISABLED)
    db.commit()
    db.refresh(user)
    return serialize_user(user)


def reset_user_password(db: Session, auth: AuthContext, user_id: int, password: str) -> None:
    user = get_user_or_404(db, user_id)
    _assert_target_editable(auth, user)
    validate_password(password)
    user.password = hash_password(password)
    revoke_user_sessions(db, user.id, RevokeReason.ADMIN_RESET)
    db.commit()


def set_user_roles(
    db: Session, auth: AuthContext, user_id: int, role_ids: list[int]
) -> dict:
    user = get_user_or_404(db, user_id)
    _assert_target_editable(auth, user)
    roles = _resolve_roles(db, auth, role_ids)
    db.execute(delete(user_role).where(user_role.c.user_id == user.id))
    if roles:
        db.execute(
            insert(user_role),
            [{"user_id": user.id, "role_id": role.id} for role in roles],
        )
    db.commit()
    db.refresh(user)
    return serialize_user(user)


def delete_user(db: Session, auth: AuthContext, user_id: int) -> None:
    user = get_user_or_404(db, user_id)
    if user.id == auth.user.id:
        raise BusinessError("不能删除当前登录账号")
    if user.is_superadmin:
        raise BusinessError("超级管理员不能删除")
    db.execute(delete(user_role).where(user_role.c.user_id == user.id))
    user.deleted_at = datetime.now()
    revoke_user_sessions(db, user.id, RevokeReason.USER_DELETED)
    db.commit()


def user_options(db: Session, auth: AuthContext, keyword: str | None = None) -> list[dict]:
    stmt = select(User).where(User.deleted_at.is_(None), User.status == Status.ENABLED)
    if keyword:
        stmt = stmt.where(
            or_(
                User.username.ilike(f"%{keyword.strip()}%"),
                User.nickname.ilike(f"%{keyword.strip()}%"),
            )
        )
    stmt = stmt.order_by(User.id.asc()).limit(50)
    return [
        {"id": user.id, "name": user.nickname, "code": user.username}
        for user in db.scalars(stmt).all()
    ]
