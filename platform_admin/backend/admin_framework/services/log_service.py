from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from admin_framework.core.constants import ONLINE_WINDOW_MINUTES, Status
from admin_framework.core.exceptions import BusinessError, NotFoundError
from admin_framework.models.log import LoginLog, OperationLog
from admin_framework.models.session import UserSession
from admin_framework.utils.pagination import paginate


def serialize_operation(log: OperationLog) -> dict[str, Any]:
    return {
        "id": log.id,
        "user_id": log.user_id,
        "username": log.username,
        "sid": log.sid,
        "module": log.module,
        "action": log.action,
        "method": log.method,
        "path": log.path,
        "perm_code": log.perm_code,
        "ip": log.ip,
        "user_agent": log.user_agent,
        "request_params": log.request_params,
        "status": log.status,
        "error_msg": log.error_msg,
        "duration_ms": log.duration_ms,
        "created_at": log.created_at,
    }


def serialize_login(log: LoginLog) -> dict[str, Any]:
    return {
        "id": log.id,
        "user_id": log.user_id,
        "username": log.username,
        "ip": log.ip,
        "user_agent": log.user_agent,
        "status": log.status,
        "message": log.message,
        "login_at": log.login_at,
    }


def list_operations(
    db: Session,
    page: int,
    page_size: int,
    username: str | None = None,
    module: str | None = None,
    status: int | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> tuple[list[dict], int]:
    stmt = select(OperationLog).order_by(OperationLog.id.desc())
    if username:
        stmt = stmt.where(OperationLog.username.ilike(f"%{username.strip()}%"))
    if module:
        stmt = stmt.where(OperationLog.module == module.strip())
    if status is not None:
        stmt = stmt.where(OperationLog.status == status)
    if start_time:
        stmt = stmt.where(OperationLog.created_at >= start_time)
    if end_time:
        stmt = stmt.where(OperationLog.created_at <= end_time)
    logs, total = paginate(db, stmt, page, page_size)
    return [serialize_operation(log) for log in logs], total


def get_operation(db: Session, log_id: int) -> dict:
    log = db.get(OperationLog, log_id)
    if log is None:
        raise NotFoundError("操作日志不存在")
    return serialize_operation(log)


def delete_operations(db: Session, ids: list[int] | None, delete_all: bool) -> int:
    if delete_all:
        result = db.execute(delete(OperationLog))
    elif ids:
        result = db.execute(delete(OperationLog).where(OperationLog.id.in_(ids)))
    else:
        raise BusinessError("请选择要删除的日志")
    db.commit()
    return int(result.rowcount or 0)


def list_logins(
    db: Session,
    page: int,
    page_size: int,
    username: str | None = None,
    status: int | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> tuple[list[dict], int]:
    stmt = select(LoginLog).order_by(LoginLog.id.desc())
    if username:
        stmt = stmt.where(LoginLog.username.ilike(f"%{username.strip()}%"))
    if status is not None:
        stmt = stmt.where(LoginLog.status == status)
    if start_time:
        stmt = stmt.where(LoginLog.login_at >= start_time)
    if end_time:
        stmt = stmt.where(LoginLog.login_at <= end_time)
    logs, total = paginate(db, stmt, page, page_size)
    return [serialize_login(log) for log in logs], total


def delete_logins(db: Session, ids: list[int] | None, delete_all: bool) -> int:
    if delete_all:
        result = db.execute(delete(LoginLog))
    elif ids:
        result = db.execute(delete(LoginLog).where(LoginLog.id.in_(ids)))
    else:
        raise BusinessError("请选择要删除的日志")
    db.commit()
    return int(result.rowcount or 0)


def _online_conditions(now: datetime):
    threshold = now - timedelta(minutes=ONLINE_WINDOW_MINUTES)
    return (
        UserSession.revoked_at.is_(None),
        UserSession.expires_at > now,
        UserSession.last_active_at >= threshold,
    )


def list_online_users(
    db: Session,
    page: int,
    page_size: int,
    username: str | None = None,
) -> tuple[list[dict], int]:
    now = datetime.now()
    stmt = (
        select(UserSession)
        .where(*_online_conditions(now))
        .order_by(UserSession.last_active_at.desc())
    )
    if username:
        from admin_framework.models.user import User

        stmt = stmt.join(User, User.id == UserSession.user_id).where(
            User.username.ilike(f"%{username.strip()}%")
        )
    sessions, total = paginate(db, stmt, page, page_size)
    items = []
    for session in sessions:
        user = session.user
        items.append(
            {
                "sid": session.sid,
                "user_id": session.user_id,
                "username": user.username if user else "",
                "nickname": user.nickname if user else "",
                "ip": session.ip,
                "user_agent": session.user_agent,
                "login_at": session.login_at,
                "last_active_at": session.last_active_at,
                "expires_at": session.expires_at,
            }
        )
    return items, total


def force_logout(db: Session, sid: str) -> None:
    session = db.scalar(select(UserSession).where(UserSession.sid == sid))
    if session is None or session.revoked_at is not None:
        raise NotFoundError("在线会话不存在")
    session.revoked_at = datetime.now()
    session.revoked_reason = "force_logout"
    db.commit()


def count_online(db: Session) -> int:
    from sqlalchemy import func

    now = datetime.now()
    return int(
        db.scalar(
            select(func.count()).select_from(UserSession).where(*_online_conditions(now))
        )
        or 0
    )


def login_logs_since(db: Session, since: datetime) -> list[datetime]:
    return list(
        db.scalars(
            select(LoginLog.login_at).where(
                LoginLog.login_at >= since, LoginLog.status == Status.ENABLED
            )
        ).all()
    )


def operation_logs_since(db: Session, since: datetime) -> list[datetime]:
    return list(
        db.scalars(
            select(OperationLog.created_at).where(
                OperationLog.created_at >= since, OperationLog.status == Status.ENABLED
            )
        ).all()
    )


def recent_logins(db: Session, limit: int = 5) -> list[dict]:
    logs = db.scalars(
        select(LoginLog).order_by(LoginLog.id.desc()).limit(limit)
    ).all()
    return [serialize_login(log) for log in logs]
