from __future__ import annotations

import inspect
from functools import wraps
from time import perf_counter
from typing import Any, Callable

from starlette.requests import Request

from admin_framework.core.exceptions import BusinessError
from admin_framework.core.logger import get_logger
from admin_framework.db.session import SessionLocal
from admin_framework.models.log import OperationLog
from admin_framework.utils.request import get_client_ip, get_user_agent
from admin_framework.utils.sanitize import dump_arguments

logger = get_logger(__name__)


def _request_context(kwargs: dict[str, Any]):
    request: Request | None = kwargs.get("request")
    auth = getattr(request.state, "auth", None) if request is not None else None
    return request, auth


def _error_message(exc: BaseException) -> str:
    if isinstance(exc, BusinessError):
        return str(exc)[:1000]
    return type(exc).__name__


def _write_log(
    *,
    module: str,
    action: str,
    perm_code: str | None,
    kwargs: dict[str, Any],
    started: float,
    status: int,
    error_msg: str | None,
) -> None:
    request, auth = _request_context(kwargs)
    duration_ms = int((perf_counter() - started) * 1000)
    try:
        with SessionLocal() as log_db:
            log_db.add(
                OperationLog(
                    user_id=auth.user.id if auth else None,
                    username=auth.user.username if auth else None,
                    sid=auth.session.sid if auth else None,
                    module=module,
                    action=action,
                    method=request.method if request else "",
                    path=request.url.path if request else "",
                    perm_code=perm_code,
                    ip=get_client_ip(request),
                    user_agent=get_user_agent(request),
                    request_params=dump_arguments(kwargs),
                    status=status,
                    error_msg=error_msg,
                    duration_ms=duration_ms,
                )
            )
            log_db.commit()
    except Exception:  # pragma: no cover - logging must never break requests
        logger.exception("写入操作日志失败")


def operation_log(module: str, action: str, perm_code: str | None = None):
    """Record sync or async mutating routes after their handler finishes."""

    def decorator(func: Callable) -> Callable:
        def audit(
            kwargs: dict[str, Any], started: float, status: int, error_msg: str | None
        ) -> None:
            _write_log(
                module=module,
                action=action,
                perm_code=perm_code,
                kwargs=kwargs,
                started=started,
                status=status,
                error_msg=error_msg,
            )

        if inspect.iscoroutinefunction(func):

            @wraps(func)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                started = perf_counter()
                status = 1
                error_msg = None
                try:
                    return await func(*args, **kwargs)
                except BaseException as exc:
                    status = 0
                    error_msg = _error_message(exc)
                    raise
                finally:
                    audit(kwargs, started, status, error_msg)

            return async_wrapper

        @wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            started = perf_counter()
            status = 1
            error_msg = None
            try:
                return func(*args, **kwargs)
            except BaseException as exc:
                status = 0
                error_msg = _error_message(exc)
                raise
            finally:
                audit(kwargs, started, status, error_msg)

        return sync_wrapper

    return decorator
