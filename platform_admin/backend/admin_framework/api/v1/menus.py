from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from admin_framework.core.deps import AuthContext, require_any_perm, require_perm
from admin_framework.core.response import success
from admin_framework.db.session import get_db
from admin_framework.schemas.menu import MenuCreate, MenuUpdate
from admin_framework.services import menu_service
from admin_framework.utils.operation_log import operation_log

router = APIRouter(prefix="/menus", tags=["菜单管理"])


@router.get("/tree", summary="菜单树")
def tree(
    include_buttons: bool = Query(True),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(
        require_any_perm("system:menu:list", "system:role:assignMenu")
    ),
):
    return success(menu_service.get_menu_tree(db, include_buttons))


@router.get("/{menu_id}", summary="菜单详情")
def get_menu(
    menu_id: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:menu:list")),
):
    return success(menu_service.serialize_menu(menu_service.get_menu_or_404(db, menu_id)))


@router.post("", summary="新增菜单")
@operation_log(module="菜单管理", action="新增菜单", perm_code="system:menu:add")
def create_menu(
    request: Request,
    payload: MenuCreate,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:menu:add")),
):
    return success(menu_service.create_menu(db, payload), "新增成功")


@router.put("/{menu_id}", summary="修改菜单")
@operation_log(module="菜单管理", action="修改菜单", perm_code="system:menu:edit")
def update_menu(
    request: Request,
    menu_id: int,
    payload: MenuUpdate,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:menu:edit")),
):
    return success(menu_service.update_menu(db, menu_id, payload), "修改成功")


@router.delete("/{menu_id}", summary="删除菜单")
@operation_log(module="菜单管理", action="删除菜单", perm_code="system:menu:delete")
def delete_menu(
    request: Request,
    menu_id: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("system:menu:delete")),
):
    menu_service.delete_menu(db, menu_id)
    return success(None, "删除成功")
