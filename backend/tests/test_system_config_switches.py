from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.management.main import app as management_app
from app.models import AuditLog, Merchant, MerchantApp, MerchantMember, SystemConfig, User
from app.services.system_configs import (
    APP_CREATION_KEY,
    MERCHANT_REGISTRATION_KEY,
    seed_builtin_configs,
)
from conftest import login


def _csrf(me: dict) -> dict[str, str]:
    return {"X-CSRF-Token": me["csrf_token"]}


def _seed_configs() -> None:
    with SessionLocal() as db:
        seed_builtin_configs(db)
        db.commit()


def _set_switch(key: str, value: str) -> None:
    _seed_configs()
    with SessionLocal() as db:
        config = db.scalar(select(SystemConfig).where(SystemConfig.config_key == key))
        assert config is not None
        config.config_value = value
        db.commit()


def test_platform_feature_defaults_apply_without_config_rows(management, data):
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(SystemConfig)) == 0

    site = management.get("/api/site")
    assert site.status_code == 200, site.text
    assert site.json()["features"] == {
        "allow_merchant_registration": True,
        "allow_app_creation": True,
    }
    me = login(management, data["merchant_email"], data["merchant_password"])
    assert me["features"] == site.json()["features"]

    _seed_configs()
    assert management.get("/api/site").json()["features"] == site.json()["features"]
    assert login(management, data["merchant_email"], data["merchant_password"])[
        "features"
    ] == site.json()["features"]


def test_disabled_merchant_registration_still_allows_plain_accounts(management, data):
    _set_switch(MERCHANT_REGISTRATION_KEY, "false")
    with SessionLocal() as db:
        users_before = int(db.scalar(select(func.count()).select_from(User)) or 0)
        merchants_before = int(db.scalar(select(func.count()).select_from(Merchant)) or 0)

    blocked_email = "blocked-new-merchant@test.local"
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as newcomer:
        blocked = newcomer.post(
            "/api/auth/register",
            json={
                "email": blocked_email,
                "password": "Register#2026",
                "display_name": "新商户申请人",
                "merchant_name": "暂不开放的新商户",
            },
        )
        assert blocked.status_code == 403, blocked.text
        assert blocked.json()["code"] == "MERCHANT_REGISTRATION_DISABLED"
        assert blocked.json()["message"] == "平台暂未开放新商户注册"
        with SessionLocal() as db:
            assert int(db.scalar(select(func.count()).select_from(User)) or 0) == users_before
            assert (
                int(db.scalar(select(func.count()).select_from(Merchant)) or 0)
                == merchants_before
            )
            assert (
                db.scalar(select(User.id).where(User.email == blocked_email)) is None
            )

        plain_email = "plain-member@test.local"
        plain = newcomer.post(
            "/api/auth/register",
            json={
                "email": plain_email,
                "password": "Register#2026",
                "display_name": "受邀成员",
            },
        )
        assert plain.status_code == 200, plain.text
        plain_me = plain.json()
        assert plain_me["created_merchant"] is None
        assert plain_me["memberships"] == []
        assert plain_me["features"]["allow_merchant_registration"] is False

        try_create = newcomer.post(
            "/api/console/merchants",
            headers=_csrf(plain_me),
            json={"name": "登录后绕过创建"},
        )
        assert try_create.status_code == 403, try_create.text
        assert try_create.json()["code"] == "MERCHANT_REGISTRATION_DISABLED"
        assert try_create.json()["message"] == "平台暂未开放新商户注册"
        with SessionLocal() as db:
            assert (
                int(db.scalar(select(func.count()).select_from(Merchant)) or 0)
                == merchants_before
            )
            plain_user = db.scalar(select(User).where(User.email == plain_email))
            assert plain_user is not None
            assert (
                db.scalar(
                    select(MerchantMember.id).where(
                        MerchantMember.user_id == plain_user.id
                    )
                )
                is None
            )

    owner = login(management, data["merchant_email"], data["merchant_password"])
    invited = management.post(
        f"/api/console/merchants/{data['merchant_id']}/members",
        headers=_csrf(owner),
        json={"email": plain_email, "role": "viewer"},
    )
    assert invited.status_code == 200, invited.text

    _set_switch(MERCHANT_REGISTRATION_KEY, "true")
    opened_email = "open-new-merchant@test.local"
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as fresh:
        opened = fresh.post(
            "/api/auth/register",
            json={
                "email": opened_email,
                "password": "Register#2026",
                "display_name": "恢复后的申请人",
                "merchant_name": "恢复注册的新商户",
            },
        )
        assert opened.status_code == 200, opened.text
        assert opened.json()["created_merchant"] is not None
        assert opened.json()["features"]["allow_merchant_registration"] is True


def test_disabled_app_creation_blocks_only_self_service(management, data):
    _set_switch(APP_CREATION_KEY, "false")
    me = login(management, data["merchant_email"], data["merchant_password"])
    assert me["features"]["allow_app_creation"] is False
    assert management.get("/api/site").json()["features"]["allow_app_creation"] is False
    with SessionLocal() as db:
        apps_before = int(db.scalar(select(func.count()).select_from(MerchantApp)) or 0)

    payload = {
        "name": "关闭期间不能新建的应用",
        "mid": "20009",
        "key": "created-after-reenable-2026",
        "allowed_channels": ["wechat_qr"],
        "fee_bps": 30,
        "timeout_minutes": 5,
        "status": "active",
    }
    blocked = management.post(
        "/api/console/apps",
        headers=_csrf(me),
        json=payload,
    )
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["code"] == "APP_CREATION_DISABLED"
    assert blocked.json()["message"] == "平台暂未开放创建新应用"
    with SessionLocal() as db:
        assert int(db.scalar(select(func.count()).select_from(MerchantApp)) or 0) == apps_before
        assert (
            db.scalar(
                select(MerchantApp.id).where(
                    MerchantApp.name == "关闭期间不能新建的应用"
                )
            )
            is None
        )
        assert (
            db.scalar(
                select(AuditLog.id).where(
                    AuditLog.action == "app.create",
                    AuditLog.detail == "关闭期间不能新建的应用",
                )
            )
            is None
        )

    edited = management.patch(
        f"/api/console/apps/{data['app_id']}",
        headers=_csrf(me),
        json={"name": "关闭期间仍可编辑"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["app"]["name"] == "关闭期间仍可编辑"
    rotated = management.post(
        f"/api/console/apps/{data['app_id']}/rotate-secret",
        headers=_csrf(me),
    )
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["key"]

    _set_switch(APP_CREATION_KEY, "true")
    created = management.post(
        "/api/console/apps",
        headers=_csrf(me),
        json=payload,
    )
    assert created.status_code == 200, created.text
    assert created.json()["app"]["name"] == payload["name"]
    assert created.json()["app"]["mid"] == payload["mid"]
    with SessionLocal() as db:
        assert (
            int(db.scalar(select(func.count()).select_from(MerchantApp)) or 0)
            == apps_before + 1
        )
