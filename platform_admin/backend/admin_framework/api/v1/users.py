from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from admin_framework.core.deps import AuthContext, require_perm
from admin_framework.core.response import page_data, success
from admin_framework.db.session import get_db
from admin_framework.schemas.user import (
    UserCreate,
    UserPasswordIn,
    UserRoleIn,
    UserStatusIn,
    UserUpdate,
)
from admin_framework.services import user_service
from admin_framework.utils.operation_log import operation_log

router = APIRouter(prefix="/users", tags=["用户管理"])


@router.get("", summary="用户列表")
def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    username: str | None = Query(None),
    nickname: str | None = Query(None),
    phone: str | None = Query(None),
    status: int | None = Query(None, ge=0, le=1),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:user:list")),
):
    items, total = user_service.list_users(
        db, auth, page, page_size, username, nickname, phone, status
    )
    return success(page_data(items, total, page, page_size))


@router.get("/{user_id}", summary="用户详情")
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:user:list")),
):
    return success(user_service.get_user_detail(db, auth, user_id))


@router.post("", summary="新增用户")
@operation_log(module="用户管理", action="新增用户", perm_code="system:user:add")
def create_user(
    request: Request,
    payload: UserCreate,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:user:add")),
):
    return success(user_service.create_user(db, auth, payload), "新增成功")


@router.put("/{user_id}", summary="修改用户")
@operation_log(module="用户管理", action="修改用户", perm_code="system:user:edit")
def update_user(
    request: Request,
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:user:edit")),
):
    return success(user_service.update_user(db, auth, user_id, payload), "修改成功")


@router.delete("/{user_id}", summary="删除用户")
@operation_log(module="用户管理", action="删除用户", perm_code="system:user:delete")
def delete_user(
    request: Request,
    user_id: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:user:delete")),
):
    user_service.delete_user(db, auth, user_id)
    return success(None, "删除成功")


@router.put("/{user_id}/status", summary="修改用户状态")
@operation_log(module="用户管理", action="修改用户状态", perm_code="system:user:changeStatus")
def set_user_status(
    request: Request,
    user_id: int,
    payload: UserStatusIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:user:changeStatus")),
):
    return success(user_service.set_user_status(db, auth, user_id, payload.status), "状态已更新")


@router.put("/{user_id}/password", summary="重置用户密码")
@operation_log(module="用户管理", action="重置用户密码", perm_code="system:user:resetPwd")
def reset_user_password(
    request: Request,
    user_id: int,
    payload: UserPasswordIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:user:resetPwd")),
):
    user_service.reset_user_password(db, auth, user_id, payload.password)
    return success(None, "密码已重置")


@router.put("/{user_id}/roles", summary="分配用户角色")
@operation_log(module="用户管理", action="分配用户角色", perm_code="system:user:assignRole")
def set_user_roles(
    request: Request,
    user_id: int,
    payload: UserRoleIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:user:assignRole")),
):
    return success(user_service.set_user_roles(db, auth, user_id, payload.role_ids), "角色已更新")
