from __future__ import annotations

class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def bad_request(message: str, code: str = "INVALID_REQUEST") -> AppError:
    return AppError(400, code, message)


def unauthorized(message: str = "请先登录", code: str = "UNAUTHORIZED") -> AppError:
    return AppError(401, code, message)


def forbidden(message: str = "没有权限执行此操作", code: str = "FORBIDDEN") -> AppError:
    return AppError(403, code, message)


def not_found(message: str = "资源不存在", code: str = "NOT_FOUND") -> AppError:
    return AppError(404, code, message)


def conflict(message: str, code: str = "CONFLICT") -> AppError:
    return AppError(409, code, message)

