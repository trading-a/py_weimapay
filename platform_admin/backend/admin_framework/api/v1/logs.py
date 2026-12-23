from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from admin_framework.core.deps import AuthContext, require_perm
from admin_framework.core.response import page_data, success
from admin_framework.db.session import get_db
from admin_framework.schemas.common import DeleteIdsIn
from admin_framework.services import log_service
from admin_framework.utils.operation_log import operation_log

router = APIRouter(prefix="/logs", tags=["日志监控"])


@router.get("/operations", summary="操作日志列表")
def list_operations(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    username: str | None = Query(None),
    module: str | None = Query(None),
    status: int | None = Query(None, ge=0, le=1),
    start_time: datetime | None = Query(None),
    end_time: datetime | None = Query(None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("monitor:operlog:list")),
):
    items, total = log_service.list_operations(
        db, page, page_size, username, module, status, start_time, end_time
    )
    return success(page_data(items, total, page, page_size))


@router.get("/operations/{log_id}", summary="操作日志详情")
def get_operation(
    log_id: int,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("monitor:operlog:list")),
):
    return success(log_service.get_operation(db, log_id))


@router.delete("/operations", summary="删除操作日志")
@operation_log(module="日志监控", action="删除操作日志", perm_code="monitor:operlog:delete")
def delete_operations(
    request: Request,
    payload: DeleteIdsIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("monitor:operlog:delete")),
):
    deleted = log_service.delete_operations(db, payload.ids, payload.all)
    return success({"deleted": deleted}, "删除成功")


@router.get("/logins", summary="登录日志列表")
def list_logins(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    username: str | None = Query(None),
    status: int | None = Query(None, ge=0, le=1),
    start_time: datetime | None = Query(None),
    end_time: datetime | None = Query(None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("monitor:loginlog:list")),
):
    items, total = log_service.list_logins(
        db, page, page_size, username, status, start_time, end_time
    )
    return success(page_data(items, total, page, page_size))


@router.delete("/logins", summary="删除登录日志")
@operation_log(module="日志监控", action="删除登录日志", perm_code="monitor:loginlog:delete")
def delete_logins(
    request: Request,
    payload: DeleteIdsIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("monitor:loginlog:delete")),
):
    deleted = log_service.delete_logins(db, payload.ids, payload.all)
    return success({"deleted": deleted}, "删除成功")


@router.get("/online", summary="在线用户列表")
def list_online(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    username: str | None = Query(None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("monitor:online:list")),
):
    items, total = log_service.list_online_users(db, page, page_size, username)
    return success(page_data(items, total, page, page_size))


@router.delete("/online/{sid}", summary="强制下线")
@operation_log(module="日志监控", action="强制下线", perm_code="monitor:online:forceLogout")
def force_logout(
    request: Request,
    sid: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(require_perm("monitor:online:forceLogout")),
):
    log_service.force_logout(db, sid)
    return success(None, "已强制下线")
