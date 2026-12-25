from __future__ import annotations

import pytest

from app.core.config import Settings
from app.core.db import SessionLocal
from app.models import ChannelAccount


def _production_settings(**overrides) -> Settings:
    values = {
        "env": "production",
        "secret_key": "s" * 40,
        "master_key": "m" * 24,
        "service_token": "t" * 24,
        "allow_private_callbacks": False,
        "cookie_secure": True,
        "platform_handoff_secret": "h" * 24,
        "site_contact": "support@weimapay.test",
    }
    values.update(overrides)
    return Settings(**values)


def test_public_site_only_lists_enabled_formal_channels(management, data):
    public_site = management.get("/api/site").json()
    assert public_site["channels"] == []

    db = SessionLocal()
    try:
        db.add(
            ChannelAccount(
                code="wechat_formal",
                display_name="微信支付",
                channel_type=1,
                provider="wechat",
                enabled=True,
                sort_order=1,
            )
        )
        db.add(
            ChannelAccount(
                code="alipay_disabled",
                display_name="支付宝",
                channel_type=2,
                provider="alipay",
                enabled=False,
                sort_order=2,
            )
        )
        db.commit()
    finally:
        db.close()

    channels = management.get("/api/site").json()["channels"]
    assert [item["code"] for item in channels] == ["wechat_formal"]


def test_public_site_hides_placeholder_contact(management):
    # 开发/测试环境可以保留示例配置，但公开接口不能把它当成联系方式。
    assert management.get("/api/site").json()["contact"] == ""


def test_production_requires_real_contact_email(data):
    settings = _production_settings()
    settings.validate_runtime()
    assert settings.public_contact == "support@weimapay.test"

    for invalid in ("", "service@example.com", "not-an-email"):
        with pytest.raises(RuntimeError, match="WM_SITE_CONTACT"):
            _production_settings(site_contact=invalid).validate_runtime()


def test_production_http_requires_explicit_opt_in(data):
    with pytest.raises(RuntimeError, match="WM_ALLOW_INSECURE_HTTP"):
        _production_settings(cookie_secure=False).validate_runtime()

    with pytest.raises(RuntimeError, match="WM_COOKIE_SECURE=false"):
        _production_settings(cookie_secure=True, allow_insecure_http=True).validate_runtime()

    _production_settings(cookie_secure=False, allow_insecure_http=True).validate_runtime()
