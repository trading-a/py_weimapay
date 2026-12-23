from __future__ import annotations

import ipaddress
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# backend/ directory (app/core/config.py -> app -> backend)
BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::([^}]*))?\}")
_ENV_PREFIX = "ADMIN_"


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = "Py Admin Framework"
    debug: bool = False
    cors_origins: list[str] = Field(default_factory=list)
    trusted_proxies: list[str] = Field(default_factory=list)
    secret_key: str = "change-me"
    timezone: str = "Asia/Shanghai"

    @field_validator("trusted_proxies")
    @classmethod
    def validate_trusted_proxies(cls, values: list[str]) -> list[str]:
        for value in values:
            try:
                ipaddress.ip_network(value, strict=False)
            except ValueError as exc:
                raise ValueError(f"无效的可信代理地址或网段: {value}") from exc
        return values


class JwtConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    algorithm: Literal["HS256"] = "HS256"
    issuer: str = "py-admin-framework"
    secret: str = "change-me"
    access_expire_minutes: int = Field(default=30, gt=0, le=10080)
    refresh_expire_days: int = Field(default=7, gt=0, le=365)


class SecurityConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bcrypt_rounds: int = Field(default=12, ge=4, le=15)
    password_min_length: int = Field(default=12, ge=8, le=72)


class DatabaseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = "sqlite:///./data/py_admin.db"
    table_prefix: str = Field(
        default="sys_",
        min_length=1,
        max_length=15,
        pattern=r"^[A-Za-z_][A-Za-z0-9_]*$",
    )
    echo: bool = False
    pool_size: int = Field(default=10, gt=0, le=100)
    pool_recycle: int = Field(default=3600, gt=0)

    @field_validator("table_prefix")
    @classmethod
    def validate_table_prefix(cls, value: str) -> str:
        # 正则约束使用 $，需额外用 fullmatch 拒绝末尾换行等字符。
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value) is None:
            raise ValueError("table_prefix 只能包含字母、数字和下划线，且不能以数字开头")
        return value


class LoggingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app: AppConfig = Field(default_factory=AppConfig)
    jwt: JwtConfig = Field(default_factory=JwtConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)

    @model_validator(mode="after")
    def validate_production_security(self):
        secret = self.jwt.secret.strip()
        self.jwt.secret = secret
        if not secret or secret == "change-me":
            raise ValueError("jwt.secret 不能为空或使用默认值 change-me")
        if not self.app.debug:
            if len(secret.encode("utf-8")) < 32 or "change-me" in secret:
                raise ValueError("生产环境 jwt.secret 必须至少 32 字节且不得包含默认占位符")
            if not self.app.cors_origins or "*" in self.app.cors_origins:
                raise ValueError("生产环境必须显式配置 cors_origins，且不能使用 *")
        return self


def _expand_env(value: Any) -> Any:
    """Recursively expand ``${VAR:default}`` placeholders in YAML values."""
    if isinstance(value, str):
        def repl(match: re.Match[str]) -> str:
            name, default = match.group(1), match.group(2)
            if name not in os.environ and default is None:
                raise ValueError(f"缺少必需的环境变量: {name}")
            return os.environ.get(name, default if default is not None else "")

        return _ENV_PATTERN.sub(repl, value)
    if isinstance(value, dict):
        return {key: _expand_env(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand_env(item) for item in value]
    return value


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _apply_env_overrides(data: dict[str, Any]) -> dict[str, Any]:
    """ADMIN_DATABASE__URL=... overrides database.url (nested via double underscore)."""
    for key, raw in os.environ.items():
        if not key.startswith(_ENV_PREFIX) or key in (
            f"{_ENV_PREFIX}CONFIG_FILE",
            f"{_ENV_PREFIX}INITIAL_PASSWORD",
        ):
            continue
        parts = key[len(_ENV_PREFIX):].lower().split("__")
        if len(parts) < 2 or not all(parts):
            continue
        cursor = data
        for part in parts[:-1]:
            child = cursor.get(part)
            if not isinstance(child, dict):
                child = {}
                cursor[part] = child
            cursor = child
        try:
            parsed: Any = yaml.safe_load(raw)
        except yaml.YAMLError:
            parsed = raw
        cursor[parts[-1]] = parsed
    return data


def _resolve_config_path() -> Path:
    configured = os.environ.get(f"{_ENV_PREFIX}CONFIG_FILE")
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else (BACKEND_DIR / path)
    return BACKEND_DIR / "config.yaml"


def load_settings() -> Settings:
    config_path = _resolve_config_path()
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_path}")

    with config_path.open("r", encoding="utf-8") as fp:
        raw = yaml.safe_load(fp) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"配置文件格式错误（应为 YAML 映射）: {config_path}")

    local_path = config_path.with_name("config.local.yaml")
    if local_path.exists() and local_path != config_path:
        with local_path.open("r", encoding="utf-8") as fp:
            local_raw = yaml.safe_load(fp) or {}
        if not isinstance(local_raw, dict):
            raise ValueError(f"本地配置格式错误（应为 YAML 映射）: {local_path}")
        raw = _deep_merge(raw, local_raw)

    raw = _expand_env(raw)
    raw = _apply_env_overrides(raw)
    return Settings.model_validate(raw)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
