from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re
from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WM_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    database_url: str = "sqlite:///./data/weimapay.db"
    secret_key: str = "dev-only-session-and-token-secret-change-me"
    master_key: str = ""
    service_token: str = "dev-only-internal-service-token-change-me"
    password_rounds: int = 10

    gateway_public_url: str = "http://127.0.0.1:8001"
    gateway_public_urls: str = ""
    management_public_url: str = "http://127.0.0.1:8000"
    gateway_internal_url: str = "http://127.0.0.1:8001"
    management_internal_url: str = "http://127.0.0.1:8000"
    ocr_service_url: str = "http://127.0.0.1:8890"
    ocr_service_token: str = ""
    qrcode_max_bytes: int = 2 * 1024 * 1024

    allow_private_callbacks: bool = True
    cookie_secure: bool = False
    allow_insecure_http: bool = False
    timezone: str = "Asia/Shanghai"
    site_name: str = "微码支付"
    site_tagline: str = "稳定、清晰、可持续的支付接入服务"
    site_contact: str = "service@example.com"
    frontend_dist: str = ""
    docs_dir: str = ""
    downloads_dir: str = ""
    enable_api_docs: bool = True
    platform_admin_url: str = "http://127.0.0.1:8100"
    platform_handoff_secret: str = "dev-only-platform-handoff-secret-change-me"

    # 生产收款必须由渠道接入完成后显式打开，测试渠道永远不会在 production 启用。
    production_payments_enabled: bool = False
    worker_batch_size: int = 20
    notification_max_attempts: int = 8
    app_push_timestamp_tolerance_seconds: int = 300

    @property
    def production(self) -> bool:
        return self.env.lower() in {"prod", "production"}

    @property
    def effective_master_key(self) -> str:
        return self.master_key or self.secret_key

    @property
    def gateway_public_hosts(self) -> list[str]:
        """返回 /pay/getPayUrl 对外公布的主机，按配置顺序去重。"""
        raw = self.gateway_public_urls.strip()
        candidates = re.split(r"[\s,]+", raw) if raw else [self.gateway_public_url]
        hosts: list[str] = []
        for candidate in candidates:
            value = candidate.strip()
            if not value:
                continue
            parsed = urlsplit(value)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                continue
            if parsed.netloc not in hosts:
                hosts.append(parsed.netloc)
        if not hosts:
            fallback = urlsplit(self.gateway_public_url).netloc
            if fallback:
                hosts.append(fallback)
        return hosts

    @property
    def public_contact(self) -> str:
        """客服邮箱为空、格式无效或仍是示例地址时，不对外展示。"""
        value = self.site_contact.strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            return ""
        if value.lower().endswith("@example.com"):
            return ""
        return value

    def validate_runtime(self) -> None:
        if not self.production:
            return
        if "dev-only" in self.secret_key or len(self.secret_key) < 32:
            raise RuntimeError("生产环境 WM_SECRET_KEY 必须替换为至少 32 字节的随机值")
        if not self.master_key or len(self.master_key) < 24:
            raise RuntimeError("生产环境必须设置独立的 WM_MASTER_KEY")
        if "dev-only" in self.service_token or len(self.service_token) < 24:
            raise RuntimeError("生产环境 WM_SERVICE_TOKEN 必须替换为随机服务凭据")
        if self.allow_private_callbacks:
            raise RuntimeError("生产环境 WM_ALLOW_PRIVATE_CALLBACKS 必须为 false")
        if self.allow_insecure_http and self.cookie_secure:
            raise RuntimeError(
                "WM_ALLOW_INSECURE_HTTP=true 时必须同时设置 WM_COOKIE_SECURE=false"
            )
        if not self.cookie_secure and not self.allow_insecure_http:
            raise RuntimeError(
                "生产环境必须启用 WM_COOKIE_SECURE 并使用 HTTPS；"
                "如明确仅通过 HTTP 提供服务，请设置 WM_ALLOW_INSECURE_HTTP=true 且 WM_COOKIE_SECURE=false"
            )
        if "dev-only" in self.platform_handoff_secret or len(self.platform_handoff_secret) < 24:
            raise RuntimeError("生产环境 WM_PLATFORM_HANDOFF_SECRET 必须替换为随机值")
        if not self.public_contact:
            raise RuntimeError("生产环境 WM_SITE_CONTACT 必须设置为真实可用的客服邮箱")

    @property
    def frontend_dist_path(self) -> Path | None:
        if self.frontend_dist:
            return Path(self.frontend_dist).resolve()
        candidate = Path(__file__).resolve().parents[3] / "frontend" / "dist"
        return candidate if candidate.is_dir() else None

    @property
    def docs_path(self) -> Path:
        if self.docs_dir:
            return Path(self.docs_dir).resolve()
        return Path(__file__).resolve().parents[3] / "docs"

    @property
    def downloads_path(self) -> Path:
        if self.downloads_dir:
            return Path(self.downloads_dir).resolve()
        return Path(__file__).resolve().parents[3] / "downloads"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_runtime()
    return settings
