from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from admin_framework.core.deps import AuthContext, require_any_perm, require_perm
from admin_framework.core.response import page_data, success
from admin_framework.db.session import get_db
from admin_framework.schemas.role import RoleCreate, RoleMenuIn, RoleUpdate
from admin_framework.services import role_service
from admin_framework.utils.operation_log import operation_log

router = APIRouter(prefix="/roles", tags=["角色管理"])


@router.get("", summary="角色列表")
def list_roles(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    name: str | None = Query(None),
    code: str | None = Query(None),
    status: int | None = Query(None, ge=0, le=1),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:role:list")),
):
    items, total = role_service.list_roles(db, page, page_size, name, code, status)
    return success(page_data(items, total, page, page_size))


@router.get("/options", summary="角色下拉选项")
def options(
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(
        require_any_perm("system:user:assignRole", "system:role:list")
    ),
):
    return success(role_service.role_options(db, auth))


@router.get("/{role_id}", summary="角色详情")
def get_role(
    role_id: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:role:list")),
):
    role = role_service.get_role_or_404(db, role_id)
    counts = role_service._count_users(db, [role.id])
    return success(role_service.serialize_role(role, counts.get(role.id, 0)))


@router.post("", summary="新增角色")
@operation_log(module="角色管理", action="新增角色", perm_code="system:role:add")
def create_role(
    request: Request,
    payload: RoleCreate,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:role:add")),
):
    return success(role_service.create_role(db, auth, payload), "新增成功")


@router.put("/{role_id}", summary="修改角色")
@operation_log(module="角色管理", action="修改角色", perm_code="system:role:edit")
def update_role(
    request: Request,
    role_id: int,
    payload: RoleUpdate,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:role:edit")),
):
    return success(role_service.update_role(db, auth, role_id, payload), "修改成功")


@router.delete("/{role_id}", summary="删除角色")
@operation_log(module="角色管理", action="删除角色", perm_code="system:role:delete")
def delete_role(
    request: Request,
    role_id: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:role:delete")),
):
    role_service.delete_role(db, role_id)
    return success(None, "删除成功")


@router.get("/{role_id}/menus", summary="角色已分配菜单")
def get_role_menus(
    role_id: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:role:assignMenu")),
):
    return success(role_service.get_role_menu_ids(db, role_id))


@router.put("/{role_id}/menus", summary="分配角色菜单")
@operation_log(module="角色管理", action="分配角色菜单", perm_code="system:role:assignMenu")
def set_role_menus(
    request: Request,
    role_id: int,
    payload: RoleMenuIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:role:assignMenu")),
):
    role_service.set_role_menus(db, auth, role_id, payload.menu_ids)
    return success(None, "菜单权限已更新")

