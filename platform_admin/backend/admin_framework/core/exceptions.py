from __future__ import annotations


class BusinessError(Exception):
    """Business rule violation rendered as ``{code, message, data: null}``."""

    def __init__(self, message: str, code: int = 40001, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class AuthError(BusinessError):
    def __init__(self, message: str = "未认证或登录已失效", code: int = 40101) -> None:
        super().__init__(message, code=code, status_code=401)


class ForbiddenError(BusinessError):
    def __init__(self, message: str = "没有操作权限", code: int = 40301) -> None:
        super().__init__(message, code=code, status_code=403)


class NotFoundError(BusinessError):
    def __init__(self, message: str = "资源不存在", code: int = 40401) -> None:
        super().__init__(message, code=code, status_code=404)


class ConflictError(BusinessError):
    def __init__(self, message: str, code: int = 40901) -> None:
        super().__init__(message, code=code, status_code=409)
