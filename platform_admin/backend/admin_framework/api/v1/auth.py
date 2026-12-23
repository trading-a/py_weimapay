from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from admin_framework.core.deps import AuthContext, get_current_auth
from admin_framework.core.response import success
from admin_framework.db.session import get_db
from admin_framework.schemas.auth import ChangePasswordIn, LoginIn, ProfileUpdateIn, RefreshIn
from admin_framework.services import auth_service
from admin_framework.utils.operation_log import operation_log

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login", summary="登录")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    return success(auth_service.login(db, payload, request))


@router.post("/refresh", summary="刷新令牌")
def refresh(payload: RefreshIn, db: Session = Depends(get_db)):
    return success(auth_service.refresh(db, payload.refresh_token))


@router.post("/logout", summary="退出登录")
@operation_log(module="认证", action="退出登录")
def logout(
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_current_auth),
):
    auth_service.logout(db, auth)
    return success(None, "已退出登录")


@router.get("/me", summary="当前用户信息")
def me(db: Session = Depends(get_db), auth: AuthContext = Depends(get_current_auth)):
    return success(auth_service.me_payload(db, auth))


@router.get("/routes", summary="当前用户菜单路由")
def routes(db: Session = Depends(get_db), auth: AuthContext = Depends(get_current_auth)):
    return success(auth_service.get_my_routes(db, auth))


@router.put("/password", summary="修改本人密码")
@operation_log(module="个人中心", action="修改密码")
def change_password(
    request: Request,
    payload: ChangePasswordIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_current_auth),
):
    auth_service.change_password(db, auth, payload.old_password, payload.new_password)
    return success(None, "密码修改成功，请重新登录")


@router.put("/profile", summary="修改本人资料")
@operation_log(module="个人中心", action="修改资料")
def update_profile(
    request: Request,
    payload: ProfileUpdateIn,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_current_auth),
):
    return success(auth_service.update_profile(db, auth, payload))
