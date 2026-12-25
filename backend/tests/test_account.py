from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.errors import AppError
from app.management.main import app as management_app
from app.models import AuditLog, BrowserSession, User
from app.services.auth import (
    generate_password,
    hash_password,
    validate_password,
    verify_password,
)
from conftest import login


def _csrf(me: dict) -> dict[str, str]:
    return {"X-CSRF-Token": me["csrf_token"]}


def test_password_validation_and_generated_password_policy():
    validate_password("Valid@123")
    for invalid in ("short1", "OnlyLetters", "12345678", "密" * 30 + "a1"):
        with pytest.raises(AppError) as exc:
            validate_password(invalid)
        assert exc.value.status_code == 400

    generated = {generate_password() for _ in range(20)}
    assert len(generated) == 20
    for password in generated:
        assert len(password) == 20
        validate_password(password)
        assert any(char.islower() for char in password)
        assert any(char.isupper() for char in password)
        assert any(char.isdigit() for char in password)
    with pytest.raises(ValueError):
        generate_password(7)


def test_profile_update_and_login_email_change(management, data):
    me = login(management, data["merchant_email"], data["merchant_password"])
    assert me["user"]["created_at"]
    assert me["user"]["last_login_at"]

    denied = management.patch("/api/auth/profile", json={"display_name": "新名字"})
    assert denied.status_code == 403
    assert denied.json()["code"] == "CSRF_INVALID"

    updated = management.patch(
        "/api/auth/profile",
        headers=_csrf(me),
        json={"display_name": "  新显示名  "},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["user"]["display_name"] == "新显示名"
    assert updated.json()["user"]["email"] == data["merchant_email"]
    assert management.get("/api/auth/me").json()["user"]["display_name"] == "新显示名"

    for payload in ({"display_name": ""}, {"display_name": "x" * 81}):
        invalid = management.patch("/api/auth/profile", headers=_csrf(me), json=payload)
        assert invalid.status_code == 400

    missing = management.patch(
        "/api/auth/profile",
        headers=_csrf(me),
        json={"email": "new-owner@test.local"},
    )
    assert missing.status_code == 400
    wrong = management.patch(
        "/api/auth/profile",
        headers=_csrf(me),
        json={"email": "new-owner@test.local", "current_password": "wrong-password"},
    )
    assert wrong.status_code == 400

    with SessionLocal() as db:
        db.add(
            User(
                email="taken@test.local",
                password_hash=hash_password("Taken@123456"),
                display_name="已占用",
                status="active",
            )
        )
        db.commit()
    taken = management.patch(
        "/api/auth/profile",
        headers=_csrf(me),
        json={
            "email": "taken@test.local",
            "current_password": data["merchant_password"],
        },
    )
    assert taken.status_code == 409

    changed = management.patch(
        "/api/auth/profile",
        headers=_csrf(me),
        json={
            "email": "NEW-OWNER@test.local",
            "current_password": data["merchant_password"],
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["user"]["email"] == "new-owner@test.local"
    assert management.get("/api/auth/me").json()["user"]["email"] == "new-owner@test.local"

    with TestClient(management_app, base_url="http://127.0.0.1:8000") as fresh:
        old_login = fresh.post(
            "/api/auth/login",
            json={"email": data["merchant_email"], "password": data["merchant_password"]},
        )
        assert old_login.status_code == 401
        new_login = fresh.post(
            "/api/auth/login",
            json={"email": "new-owner@test.local", "password": data["merchant_password"]},
        )
        assert new_login.status_code == 200, new_login.text

    with SessionLocal() as db:
        audits = list(
            db.scalars(select(AuditLog).where(AuditLog.action == "account.profile_update"))
        )
        assert any("姓名" in row.detail for row in audits)
        assert any("登录邮箱" in row.detail for row in audits)


def test_platform_entry_account_keeps_its_login_email(management):
    with SessionLocal() as db:
        db.add(
            User(
                email="marker@test.local",
                password_hash=hash_password("Marker@123456"),
                display_name="平台入口",
                platform_role="admin",
                status="active",
            )
        )
        db.commit()
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as portal:
        me = login(portal, "marker@test.local", "Marker@123456")
        assert me["platform_admin_entry"] is True
        denied = portal.patch(
            "/api/auth/profile",
            headers=_csrf(me),
            json={"email": "other@test.local", "current_password": "Marker@123456"},
        )
        assert denied.status_code == 400
        renamed = portal.patch(
            "/api/auth/profile",
            headers=_csrf(me),
            json={"display_name": "平台入口改名"},
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["user"]["email"] == "marker@test.local"
        assert renamed.json()["user"]["display_name"] == "平台入口改名"


def test_password_change_revokes_other_sessions(management, data):
    me = login(management, data["merchant_email"], data["merchant_password"])
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as second:
        login(second, data["merchant_email"], data["merchant_password"])

        denied = management.post(
            "/api/auth/change-password",
            json={
                "current_password": data["merchant_password"],
                "new_password": "Changed@2026",
            },
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "CSRF_INVALID"

        wrong = management.post(
            "/api/auth/change-password",
            headers=_csrf(me),
            json={"current_password": "bad-password", "new_password": "Changed@2026"},
        )
        assert wrong.status_code == 400
        for weak in ("short", "abcdefgh", "12345678"):
            invalid = management.post(
                "/api/auth/change-password",
                headers=_csrf(me),
                json={"current_password": data["merchant_password"], "new_password": weak},
            )
            assert invalid.status_code == 400
        same = management.post(
            "/api/auth/change-password",
            headers=_csrf(me),
            json={
                "current_password": data["merchant_password"],
                "new_password": data["merchant_password"],
            },
        )
        assert same.status_code == 400

        changed = management.post(
            "/api/auth/change-password",
            headers=_csrf(me),
            json={
                "current_password": data["merchant_password"],
                "new_password": "Changed@2026",
            },
        )
        assert changed.status_code == 200, changed.text
        assert changed.json() == {"ok": True, "revoked_sessions": 1}

        assert management.get("/api/auth/me").status_code == 200
        assert second.get("/api/auth/me").status_code == 401

        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.email == data["merchant_email"]))
            assert verify_password("Changed@2026", user.password_hash)
            assert not verify_password(data["merchant_password"], user.password_hash)
            audit = db.scalar(
                select(AuditLog).where(AuditLog.action == "account.password_change")
            )
            assert audit is not None
            assert audit.detail == "已退出其他设备会话 1 个"
            revoked = list(
                db.scalars(
                    select(BrowserSession).where(
                        BrowserSession.user_id == data["owner_id"],
                        BrowserSession.revoked_at.is_not(None),
                    )
                )
            )
            assert len(revoked) == 1

        with TestClient(management_app, base_url="http://127.0.0.1:8000") as fresh:
            old_login = fresh.post(
                "/api/auth/login",
                json={
                    "email": data["merchant_email"],
                    "password": data["merchant_password"],
                },
            )
            assert old_login.status_code == 401
            new_login = fresh.post(
                "/api/auth/login",
                json={"email": data["merchant_email"], "password": "Changed@2026"},
            )
            assert new_login.status_code == 200, new_login.text
