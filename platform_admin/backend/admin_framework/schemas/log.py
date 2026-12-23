from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class OperationLogOut(BaseModel):
    id: int
    user_id: int | None = None
    username: str | None = None
    sid: str | None = None
    module: str
    action: str
    method: str
    path: str
    perm_code: str | None = None
    ip: str | None = None
    user_agent: str | None = None
    request_params: str | None = None
    status: int = 1
    error_msg: str | None = None
    duration_ms: int = 0
    created_at: datetime | None = None


class LoginLogOut(BaseModel):
    id: int
    user_id: int | None = None
    username: str
    ip: str | None = None
    user_agent: str | None = None
    status: int = 1
    message: str | None = None
    login_at: datetime | None = None


class OnlineUserOut(BaseModel):
    sid: str
    user_id: int
    username: str
    nickname: str
    ip: str | None = None
    user_agent: str | None = None
    login_at: datetime | None = None
    last_active_at: datetime | None = None
    expires_at: datetime | None = None
