from __future__ import annotations

import io
import json
import uuid
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from PIL import Image

from admin_framework.core.constants import SUPERADMIN_ROLE_CODE
from admin_framework.core.security import hash_password as admin_hash_password
from admin_framework.db.session import SessionLocal as AdminSession
from admin_framework.models.associations import role_menu, user_role
from admin_framework.models.log import OperationLog
from admin_framework.models.menu import Menu
from admin_framework.models.role import Role
from admin_framework.models.user import User as AdminUser
from app.core.db import SessionLocal
from app.core.frontend_host import mount_spa_frontend
from app.core.timeutil import now_utc
from app.models import (
    AppPublication,
    AppPushLog,
    AuditLog,
    BrowserSession,
    ChannelAccount,
    Merchant,
    MerchantApp,
    NotificationAttempt,
    NotificationJob,
    Payment,
    QrCode,
    Refund,
    SystemConfig,
    User,
    WalletLedger,
)
from app.services.auth import (
    hash_password as business_hash_password,
    validate_password as validate_business_password,
    verify_password as verify_business_password,
)
from app.services.control import create_app, create_merchant
from app.services.payments import (
    confirm_payment,
    create_payment,
    create_refund,
    start_attempt,
)
from app.services.system_configs import (
    APP_CREATION_KEY,
    MERCHANT_REGISTRATION_KEY,
    seed_builtin_configs,
)


def _admin_login(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin@weimapay.local", "password": "Admin@123456"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _limited_admin_headers(client, permissions: list[str]) -> dict[str, str]:
    suffix = uuid.uuid4().hex[:8]
    password = "Operator@123456"
    with AdminSession() as db:
        menus = list(
            db.scalars(
                select(Menu).where(
                    Menu.permission.in_(permissions),
                    Menu.deleted_at.is_(None),
                    Menu.status == 1,
                )
            )
        )
        assert {menu.permission for menu in menus} == set(permissions)
        role = Role(
            name=f"商户用户运营-{suffix}",
            code=f"merchant_user_operator_{suffix}",
            status=1,
            is_builtin=False,
        )
        user = AdminUser(
            username=f"merchant-operator-{suffix}",
            password=admin_hash_password(password),
            nickname="商户用户运营",
            status=1,
            is_superadmin=False,
        )
        db.add_all([role, user])
        db.flush()
        db.execute(
            role_menu.insert(),
            [{"role_id": role.id, "menu_id": menu.id} for menu in menus],
        )
        db.execute(user_role.insert(), [{"user_id": user.id, "role_id": role.id}])
        db.commit()
        username = user.username
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def test_independent_admin_login_and_business_apis(admin_client, env):
    assert admin_client.get("/api/v1/payment-admin/overview").status_code == 401
    headers = _admin_login(admin_client)
    for path in (
        "/api/v1/payment-admin/overview",
        "/api/v1/payment-admin/statistics",
        "/api/v1/payment-admin/merchants",
        "/api/v1/payment-admin/channels",
        "/api/v1/payment-admin/apps",
        "/api/v1/payment-admin/payments",
        "/api/v1/payment-admin/refunds",
        "/api/v1/payment-admin/notifications",
        "/api/v1/payment-admin/qrcodes",
        "/api/v1/payment-admin/audit",
    ):
        response = admin_client.get(path, headers=headers)
        assert response.status_code == 200, f"{path}: {response.text[:300]}"
        assert response.json()["code"] == 0

    listing = admin_client.get("/api/v1/payment-admin/merchants", headers=headers).json()["data"]
    assert any(item["id"] == env["merchant_id"] for item in listing["items"])

    approved = admin_client.post(
        f"/api/v1/payment-admin/merchants/{env['merchant_id']}/approve",
        headers=headers,
        json={"reason": "平台后台审核通过"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["status"] == "active"
    suspended = admin_client.post(
        f"/api/v1/payment-admin/merchants/{env['merchant_id']}/suspend",
        headers=headers,
        json={"reason": "平台后台测试暂停"},
    )
    assert suspended.status_code == 200, suspended.text
    assert suspended.json()["data"]["status"] == "suspended"


def test_admin_channel_provider_switch_is_validated(admin_client, env):
    headers = _admin_login(admin_client)
    channels = admin_client.get(
        "/api/v1/payment-admin/channels", headers=headers
    ).json()["data"]
    wechat = next(item for item in channels if item["code"] == "wechat_qr")
    try:
        invalid = admin_client.patch(
            f"/api/v1/payment-admin/channels/{wechat['id']}",
            headers=headers,
            json={"provider": "not-a-provider"},
        )
        assert invalid.status_code != 200

        switched = admin_client.patch(
            f"/api/v1/payment-admin/channels/{wechat['id']}",
            headers=headers,
            json={"provider": "personal_qr"},
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["data"]["channel"]["provider"] == "personal_qr"
        with SessionLocal() as db:
            assert db.get(ChannelAccount, wechat["id"]).provider == "personal_qr"
    finally:
        restored = admin_client.patch(
            f"/api/v1/payment-admin/channels/{wechat['id']}",
            headers=headers,
            json={"provider": "test"},
        )
        assert restored.status_code == 200, restored.text


def test_portal_platform_entry_requires_marker_and_handoffs_to_separate_admin(admin_client, merchant_client, env):
    # 普通商户账号没有平台入口。
    owner_login = merchant_client.post(
        "/api/auth/login", json={"email": "owner@split.test", "password": "Owner@123456"}
    )
    assert owner_login.status_code == 200
    assert owner_login.json()["platform_admin_entry"] is False
    assert merchant_client.get("/api/auth/platform-entry", follow_redirects=False).status_code == 403

    # 平台管理员入口账号能看到门户入口标记，但商户后端不授予任何平台权限。
    entry_login = merchant_client.post(
        "/api/auth/login", json={"email": env["marker_email"], "password": "Admin@123456"}
    )
    assert entry_login.status_code == 200
    me = entry_login.json()
    assert me["platform_admin_entry"] is True
    assert me["is_platform"] is False
    assert "permissions" not in me
    assert me["active_scope"]["type"] != "platform"
    assert merchant_client.get("/api/console/merchants").json()["items"] == []
    assert merchant_client.get("/api/console/audit").status_code == 403

    entry = merchant_client.get("/api/auth/platform-entry", follow_redirects=False)
    assert entry.status_code == 302
    target = urlsplit(entry.headers["location"])
    assert target.port == 8100 and target.path == "/sso"
    token = parse_qs(target.query)["token"][0]

    # 短时凭据只能换取独立后台自己的 JWT；商户 Cookie 不能访问平台 API。
    assert admin_client.get("/api/v1/payment-admin/merchants").status_code == 401
    handoff = admin_client.post("/api/v1/auth/handoff", json={"token": token})
    assert handoff.status_code == 200, handoff.text
    admin_headers = {"Authorization": f"Bearer {handoff.json()['data']['access_token']}"}
    assert admin_client.get("/api/v1/payment-admin/merchants", headers=admin_headers).status_code == 200
    forged = token[:-1] + ("1" if token[-1] != "1" else "2")
    assert admin_client.post("/api/v1/auth/handoff", json={"token": forged}).status_code == 403


def test_admin_app_push_monitor_and_admin_only_protocol(admin_client, merchant_client):
    with SessionLocal() as db:
        row = AppPushLog(
            mid="10001",
            channel_type=1,
            price_text="1.00",
            timestamp_text="1798000000",
            outcome="accepted",
            success=True,
            response_code=1,
            message="成功",
            request_method="POST",
            request_url="http://127.0.0.1:8001/appPush",
            client_ip="127.0.0.1",
            request_headers='{"content-type":"application/x-www-form-urlencoded"}',
            request_params='{"id":"10001","price":"1.00","sign":"abc"}',
            request_body="id=10001&price=1.00&sign=abc",
            response_body='{"code":1,"msg":"成功","data":null}',
            duration_ms=12,
        )
        db.add(row)
        db.commit()
        log_id = row.id

    headers = _admin_login(admin_client)
    listing = admin_client.get("/api/v1/payment-admin/app-push", headers=headers)
    assert listing.status_code == 200, listing.text
    assert any(item["id"] == log_id for item in listing.json()["data"]["items"])
    summary = admin_client.get("/api/v1/payment-admin/app-push/summary", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["data"]["accepted"] >= 1
    detail = admin_client.get(f"/api/v1/payment-admin/app-push/{log_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["request"]["params"]["sign"] == "abc"
    assert detail.json()["data"]["response"]["body"]["code"] == 1

    # 协议只在平台管理员后端，公开文档白名单和商户端都没有。
    assert admin_client.get("/api/v1/payment-admin/app-push/protocol").status_code == 401
    protocol = admin_client.get("/api/v1/payment-admin/app-push/protocol", headers=headers)
    assert protocol.status_code == 200, protocol.text
    assert protocol.json()["data"]["admin_only"] is True
    assert "md5(type + price + t + key)" in protocol.json()["data"]["markdown"]
    public_docs = merchant_client.get("/api/integration-docs")
    assert public_docs.status_code == 200
    assert all("app" not in item["slug"] for item in public_docs.json()["items"])
    assert merchant_client.get("/api/integration-docs/app-push-protocol").status_code == 404


def test_admin_notification_detail_exposes_http_packet_history(admin_client, env):
    now = now_utc()
    with SessionLocal() as db:
        job = NotificationJob(
            event_id="evt_packet_detail_test",
            event_type="payment.succeeded",
            payment_id=0,
            merchant_id=env["merchant_id"],
            app_id=0,
            request_url="http://merchant.test/notify?price=1.00",
            request_body="",
            status="delivered",
            attempts=1,
            next_attempt_at=now,
            delivered_at=now,
        )
        db.add(job)
        db.flush()
        db.add(
            NotificationAttempt(
                job_id=job.id,
                event_id=job.event_id,
                attempt_no=1,
                started_at=now,
                finished_at=now,
                duration_ms=123,
                request_method="GET",
                request_url="http://merchant.test/notify?price=1.00",
                request_headers='{"User-Agent":"Weimapay/1.0"}',
                request_body="",
                response_status=200,
                response_headers='{"content-type":"text/plain"}',
                response_body="success",
                success=True,
                error_message="",
            )
        )
        db.commit()
        job_id = job.id

    headers = _admin_login(admin_client)
    detail = admin_client.get(
        f"/api/v1/payment-admin/notifications/{job_id}", headers=headers
    )
    assert detail.status_code == 200, detail.text
    attempts = detail.json()["data"]["attempts"]
    assert len(attempts) == 1
    assert attempts[0]["request_method"] == "GET"
    assert attempts[0]["response_status"] == 200
    assert attempts[0]["response_body"] == "success"
    assert attempts[0]["duration_ms"] == 123
    assert attempts[0]["success"] is True


def test_platform_frontend_and_api_share_one_port(tmp_path):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    index_html = '<!doctype html><html><body><div id="app"></div></body></html>'
    (dist / "index.html").write_text(index_html, encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    (assets / "index-demo.js").write_text("console.log('platform admin')", encoding="utf-8")

    test_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @test_app.get("/api/v1/ping")
    def ping():
        return {"ok": True}

    @test_app.get("/health")
    def health():
        return {"status": "ok"}

    reserved = {"api", "docs", "redoc", "openapi.json", "health", "ready"}
    assert mount_spa_frontend(test_app, dist, reserved_first_segments=reserved) is True
    with TestClient(test_app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert root.text == index_html
        head = client.head("/")
        assert head.status_code == 200
        assert head.content == b""

        deep_link = client.get("/payment/app-push?outcome=accepted")
        assert deep_link.status_code == 200
        assert deep_link.text == index_html
        assert client.get("/sso?token=test").text == index_html
        assert client.get("/favicon.svg").text == "<svg></svg>"
        assert "platform admin" in client.get("/assets/index-demo.js").text

        assert client.get("/api/v1/ping").json() == {"ok": True}
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/api/v1/missing").status_code == 404
        assert client.get("/docs").status_code == 404
        assert client.get("/assets/missing.js").status_code == 404
        assert client.get("/missing.png").status_code == 404
        assert client.get("/%2e%2e/README.md").status_code == 404

    unbuilt_app = FastAPI()
    assert (
        mount_spa_frontend(unbuilt_app, tmp_path / "missing-dist", reserved_first_segments=reserved)
        is False
    )
    with TestClient(unbuilt_app) as client:
        assert client.get("/").status_code == 404


def test_admin_merchant_users_listing_and_status(admin_client, merchant_client, env):
    assert admin_client.get("/api/v1/payment-admin/merchant-users").status_code == 401
    headers = _admin_login(admin_client)

    listing = admin_client.get("/api/v1/payment-admin/merchant-users", headers=headers)
    assert listing.status_code == 200, listing.text
    items = listing.json()["data"]["items"]
    owner = next(item for item in items if item["email"] == "owner@split.test")
    assert owner["status"] == "active"
    assert owner["merchant_count"] == 1
    assert owner["merchants"][0]["merchant_id"] == env["merchant_id"]
    assert owner["merchants"][0]["merchant_name"] == "拆分测试商户"
    # 仅有平台入口标记、没有商户归属的账号不属于商户用户。
    assert all(item["email"] != env["marker_email"] for item in items)

    by_keyword = admin_client.get(
        "/api/v1/payment-admin/merchant-users",
        headers=headers,
        params={"q": "拆分测试"},
    )
    assert by_keyword.status_code == 200, by_keyword.text
    assert [item["email"] for item in by_keyword.json()["data"]["items"]] == ["owner@split.test"]
    login = merchant_client.post(
        "/api/auth/login", json={"email": "owner@split.test", "password": "Owner@123456"}
    )
    assert login.status_code == 200, login.text

    no_reason = admin_client.patch(
        f"/api/v1/payment-admin/merchant-users/{owner['id']}/status",
        headers=headers,
        json={"status": "disabled"},
    )
    assert no_reason.status_code == 400
    bad_status = admin_client.patch(
        f"/api/v1/payment-admin/merchant-users/{owner['id']}/status",
        headers=headers,
        json={"status": "deleted", "reason": "不存在"},
    )
    assert bad_status.status_code == 400

    disabled = admin_client.patch(
        f"/api/v1/payment-admin/merchant-users/{owner['id']}/status",
        headers=headers,
        json={"status": "disabled", "reason": "平台测试停用"},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["data"]["status"] == "disabled"
    assert disabled.json()["data"]["merchant_count"] == 1

    blocked_login = merchant_client.post(
        "/api/auth/login", json={"email": "owner@split.test", "password": "Owner@123456"}
    )
    assert blocked_login.status_code == 403
    assert merchant_client.get("/api/auth/me").status_code == 401

    with SessionLocal() as db:
        assert db.get(User, owner["id"]).status == "disabled"
        sessions = list(
            db.scalars(select(BrowserSession).where(BrowserSession.user_id == owner["id"]))
        )
        assert sessions and all(session.revoked_at is not None for session in sessions)
        audit = db.scalar(
            select(AuditLog)
            .where(
                AuditLog.action == "merchant_user.disable",
                AuditLog.target_id == str(owner["id"]),
            )
            .order_by(AuditLog.id.desc())
        )
        assert audit is not None
        assert audit.actor_type == "platform_admin"
        assert audit.detail == "owner@split.test：平台测试停用"

    enabled = admin_client.patch(
        f"/api/v1/payment-admin/merchant-users/{owner['id']}/status",
        headers=headers,
        json={"status": "active", "reason": "平台测试恢复"},
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["data"]["status"] == "active"
    restored_login = merchant_client.post(
        "/api/auth/login", json={"email": "owner@split.test", "password": "Owner@123456"}
    )
    assert restored_login.status_code == 200, restored_login.text


def test_admin_merchant_password_permissions_and_target_scope(admin_client, env):
    from scripts.seed_payment_menus import seed_payment_menus

    seed_payment_menus()
    headers = _admin_login(admin_client)
    with SessionLocal() as db:
        owner, _ = _new_owner_and_merchant(db, "密码权限")
        db.commit()
        owner_id = owner.id
        original_hash = owner.password_hash
        marker_id = db.scalar(select(User.id).where(User.email == env["marker_email"]))

    base = f"/api/v1/payment-admin/merchant-users/{owner_id}/password"
    assert admin_client.put(base, json={"password": "Changed@123456"}).status_code == 401
    assert admin_client.post(f"{base}/reset", json={}).status_code == 401

    limited = _limited_admin_headers(
        admin_client,
        ["payment:merchant_user:list", "payment:merchant_user:manage"],
    )
    listed = admin_client.get("/api/v1/payment-admin/merchant-users", headers=limited)
    assert listed.status_code == 200, listed.text
    forbidden_change = admin_client.put(
        base, headers=limited, json={"password": "Changed@123456"}
    )
    assert forbidden_change.status_code == 403
    forbidden_reset = admin_client.post(f"{base}/reset", headers=limited, json={})
    assert forbidden_reset.status_code == 403
    with SessionLocal() as db:
        user = db.get(User, owner_id)
        assert user.password_hash == original_hash
        assert verify_business_password("Owner@123456", user.password_hash)

    for target_id in (marker_id, 987654321):
        not_merchant_user = admin_client.put(
            f"/api/v1/payment-admin/merchant-users/{target_id}/password",
            headers=headers,
            json={"password": "Changed@123456"},
        )
        assert not_merchant_user.status_code == 404, not_merchant_user.text
        reset_not_merchant_user = admin_client.post(
            f"/api/v1/payment-admin/merchant-users/{target_id}/password/reset",
            headers=headers,
        )
        assert reset_not_merchant_user.status_code == 404, reset_not_merchant_user.text


def test_admin_merchant_password_modify_reset_and_sessions(admin_client, merchant_client, env):
    headers = _admin_login(admin_client)
    with SessionLocal() as db:
        owner, merchant = _new_owner_and_merchant(db, "密码修改")
        second_merchant = create_merchant(
            db,
            name=f"密码修改二号-{uuid.uuid4().hex[:8]}",
            owner_user_id=owner.id,
        )
        db.commit()
        owner_id = owner.id
        owner_email = owner.email
        original_hash = owner.password_hash
        owned_merchant_ids = [merchant.id, second_merchant.id]

    base = f"/api/v1/payment-admin/merchant-users/{owner_id}"
    old_password = "Owner@123456"

    for _ in range(2):
        merchant_client.cookies.clear()
        login = merchant_client.post(
            "/api/auth/login", json={"email": owner_email, "password": old_password}
        )
        assert login.status_code == 200, login.text
    with SessionLocal() as db:
        active_before = list(
            db.scalars(
                select(BrowserSession).where(
                    BrowserSession.user_id == owner_id,
                    BrowserSession.revoked_at.is_(None),
                )
            )
        )
        assert len(active_before) == 2

    invalid_passwords = (
        "short1",
        "OnlyLetters",
        "12345678",
        "密" * 30 + "a1",
        old_password,
    )
    for bad_password in invalid_passwords:
        invalid = admin_client.put(
            f"{base}/password",
            headers=headers,
            json={"password": bad_password, "reason": "无效测试"},
        )
        assert invalid.status_code == 400, (bad_password, invalid.text)
    with SessionLocal() as db:
        user = db.get(User, owner_id)
        assert user.password_hash == original_hash
        assert (
            len(
                list(
                    db.scalars(
                        select(BrowserSession).where(
                            BrowserSession.user_id == owner_id,
                            BrowserSession.revoked_at.is_(None),
                        )
                    )
                )
            )
            == 2
        )

    chosen_password = "Changed@654321"
    changed = admin_client.put(
        f"{base}/password",
        headers=headers,
        json={"password": chosen_password, "reason": "工单 A-1"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"] == {"revoked_sessions": 2}

    with SessionLocal() as db:
        user = db.get(User, owner_id)
        assert user.status == "active"
        assert verify_business_password(chosen_password, user.password_hash)
        assert not verify_business_password(old_password, user.password_hash)
        owned_merchant_rows = list(
            db.scalars(
                select(Merchant).where(Merchant.owner_user_id == owner_id)
            )
        )
        assert sorted(row.id for row in owned_merchant_rows) == sorted(owned_merchant_ids)
        session_rows = list(
            db.scalars(select(BrowserSession).where(BrowserSession.user_id == owner_id))
        )
        assert len(session_rows) == 2
        assert all(row.revoked_at is not None for row in session_rows)
        audit = db.scalar(
            select(AuditLog)
            .where(
                AuditLog.action == "merchant_user.password_change",
                AuditLog.target_id == str(owner_id),
            )
            .order_by(AuditLog.id.desc())
        )
        assert audit is not None
        assert audit.actor_type == "platform_admin"
        assert audit.target_type == "merchant_user"
        assert audit.merchant_id is None
        assert owner_email in audit.detail
        assert "工单 A-1" in audit.detail
        assert "吊销会话 2 个" in audit.detail
        assert chosen_password not in audit.detail
        assert user.password_hash not in audit.detail

    with AdminSession() as db:
        operation = db.scalar(
            select(OperationLog)
            .where(
                OperationLog.action == "修改商户用户密码",
                OperationLog.path == f"{base}/password",
            )
            .order_by(OperationLog.id.desc())
        )
        assert operation is not None
        assert operation.status == 1
        assert operation.perm_code == "payment:merchant_user:password"
        assert chosen_password not in (operation.request_params or "")
        assert '"password": "***"' in (operation.request_params or "")

    merchant_client.cookies.clear()
    old_login = merchant_client.post(
        "/api/auth/login", json={"email": owner_email, "password": old_password}
    )
    assert old_login.status_code == 401
    chosen_login = merchant_client.post(
        "/api/auth/login", json={"email": owner_email, "password": chosen_password}
    )
    assert chosen_login.status_code == 200, chosen_login.text

    reset = admin_client.post(
        f"{base}/password/reset",
        headers=headers,
        json={"reason": "忘记密码"},
    )
    assert reset.status_code == 200, reset.text
    assert reset.headers["cache-control"] == "no-store"
    assert reset.headers["pragma"] == "no-cache"
    generated = reset.json()["data"]["password"]
    assert reset.json()["data"]["revoked_sessions"] == 1
    assert len(generated) == 20
    validate_business_password(generated)
    assert generated != chosen_password

    with SessionLocal() as db:
        user = db.get(User, owner_id)
        assert verify_business_password(generated, user.password_hash)
        assert not verify_business_password(chosen_password, user.password_hash)
        assert generated != user.password_hash
        sessions = list(
            db.scalars(select(BrowserSession).where(BrowserSession.user_id == owner_id))
        )
        assert len(sessions) == 3
        assert all(row.revoked_at is not None for row in sessions)
        audit = db.scalar(
            select(AuditLog)
            .where(
                AuditLog.action == "merchant_user.password_reset",
                AuditLog.target_id == str(owner_id),
            )
            .order_by(AuditLog.id.desc())
        )
        assert audit is not None
        assert audit.actor_type == "platform_admin"
        assert audit.merchant_id is None
        assert owner_email in audit.detail
        assert "忘记密码" in audit.detail
        assert generated not in audit.detail
    with AdminSession() as db:
        operation = db.scalar(
            select(OperationLog)
            .where(
                OperationLog.action == "重置商户用户密码",
                OperationLog.path == f"{base}/password/reset",
            )
            .order_by(OperationLog.id.desc())
        )
        assert operation is not None
        assert operation.status == 1
        assert generated not in (operation.request_params or "")
        assert chosen_password not in (operation.request_params or "")

    merchant_client.cookies.clear()
    generated_login = merchant_client.post(
        "/api/auth/login", json={"email": owner_email, "password": generated}
    )
    assert generated_login.status_code == 200, generated_login.text
    reset_again = admin_client.post(f"{base}/password/reset", headers=headers)
    assert reset_again.status_code == 200, reset_again.text
    second_generated = reset_again.json()["data"]["password"]
    assert second_generated != generated
    assert reset_again.json()["data"]["revoked_sessions"] == 1
    validate_business_password(second_generated)
    merchant_client.cookies.clear()
    assert (
        merchant_client.post(
            "/api/auth/login", json={"email": owner_email, "password": generated}
        ).status_code
        == 401
    )
    assert (
        merchant_client.post(
            "/api/auth/login", json={"email": owner_email, "password": second_generated}
        ).status_code
        == 200
    )

    disabled = admin_client.patch(
        f"{base}/status",
        headers=headers,
        json={"status": "disabled", "reason": "密码管理测试停用"},
    )
    assert disabled.status_code == 200, disabled.text
    disabled_password = "Disabled@123456"
    disabled_change = admin_client.put(
        f"{base}/password",
        headers=headers,
        json={"password": disabled_password},
    )
    assert disabled_change.status_code == 200, disabled_change.text
    assert disabled_change.json()["data"]["revoked_sessions"] == 0
    merchant_client.cookies.clear()
    blocked = merchant_client.post(
        "/api/auth/login", json={"email": owner_email, "password": disabled_password}
    )
    assert blocked.status_code == 403
    disabled_reset = admin_client.post(f"{base}/password/reset", headers=headers)
    assert disabled_reset.status_code == 200, disabled_reset.text
    disabled_generated = disabled_reset.json()["data"]["password"]
    validate_business_password(disabled_generated)
    merchant_client.cookies.clear()
    still_blocked = merchant_client.post(
        "/api/auth/login", json={"email": owner_email, "password": disabled_generated}
    )
    assert still_blocked.status_code == 403
    with SessionLocal() as db:
        assert db.get(User, owner_id).status == "disabled"


def test_payment_menu_seed_includes_merchant_users(env):
    from scripts.seed_payment_menus import seed_payment_menus

    seed_payment_menus()
    with AdminSession() as db:
        menu = db.scalar(
            select(Menu).where(Menu.permission == "payment:merchant_user:list")
        )
        assert menu is not None
        assert menu.path == "/payment/merchant-users"
        assert menu.component == "payment/merchant-users/index"
        button = db.scalar(
            select(Menu).where(Menu.permission == "payment:merchant_user:manage")
        )
        assert button is not None
        password_button = db.scalar(
            select(Menu).where(Menu.permission == "payment:merchant_user:password")
        )
        assert password_button is not None
        assert password_button.name == "修改/重置商户用户密码"
        assert password_button.parent_id == menu.id
        role = db.scalar(select(Role).where(Role.code == SUPERADMIN_ROLE_CODE))
        assert role is not None
        assert (
            db.scalar(
                select(role_menu.c.role_id).where(
                    role_menu.c.role_id == role.id,
                    role_menu.c.menu_id == password_button.id,
                )
            )
            == role.id
        )


def test_system_config_crud_permissions_and_builtin_protection(admin_client):
    with SessionLocal() as db:
        seed_builtin_configs(db)
        db.commit()
    headers = _admin_login(admin_client)
    base = "/api/v1/system-configs"

    assert admin_client.get(base).status_code == 401
    read_only = _limited_admin_headers(admin_client, ["system:config:list"])
    listing = admin_client.get(base, headers=read_only)
    assert listing.status_code == 200, listing.text
    items = listing.json()["data"]["items"]
    builtin = next(
        item for item in items if item["config_key"] == MERCHANT_REGISTRATION_KEY
    )
    assert builtin["is_builtin"] is True
    assert builtin["value_type"] == "bool"
    assert builtin["config_value"] == "true"
    assert (
        admin_client.post(
            base,
            headers=read_only,
            json={"name": "无权限", "config_key": "test.denied", "config_value": "x"},
        ).status_code
        == 403
    )
    assert (
        admin_client.put(
            f"{base}/{builtin['id']}",
            headers=read_only,
            json={"config_value": "false"},
        ).status_code
        == 403
    )
    assert (
        admin_client.delete(f"{base}/{builtin['id']}", headers=read_only).status_code
        == 403
    )

    created = admin_client.post(
        base,
        headers=headers,
        json={
            "name": "测试开关",
            "config_key": "test.feature.flag",
            "config_value": "false",
            "config_group": "test",
            "value_type": "bool",
            "remark": "测试用",
        },
    )
    assert created.status_code == 200, created.text
    created_data = created.json()["data"]
    created_id = created_data["id"]
    assert created_data["is_builtin"] is False
    assert created_data["config_value"] == "false"
    assert created_data["updated_at"]
    assert (
        admin_client.post(
            base,
            headers=headers,
            json={
                "name": "重复键",
                "config_key": "test.feature.flag",
                "config_value": "true",
                "value_type": "bool",
            },
        ).status_code
        == 409
    )
    assert (
        admin_client.post(
            base,
            headers=headers,
            json={
                "name": "非法整数",
                "config_key": "test.invalid.int",
                "config_value": "abc",
                "value_type": "int",
            },
        ).status_code
        == 400
    )
    assert (
        admin_client.post(
            base,
            headers=headers,
            json={
                "name": "非法键",
                "config_key": "Bad Key",
                "config_value": "true",
                "value_type": "bool",
            },
        ).status_code
        == 400
    )

    updated = admin_client.put(
        f"{base}/{created_id}",
        headers=headers,
        json={"name": "测试开关改名", "config_value": "true", "remark": "已修改"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["name"] == "测试开关改名"
    assert updated.json()["data"]["config_value"] == "true"
    assert (
        admin_client.put(
            f"{base}/{created_id}",
            headers=headers,
            json={"value_type": "int", "config_value": "not-an-int"},
        ).status_code
        == 400
    )

    assert (
        admin_client.delete(f"{base}/{builtin['id']}", headers=headers).status_code
        == 400
    )
    assert (
        admin_client.put(
            f"{base}/{builtin['id']}",
            headers=headers,
            json={"config_key": "renamed.builtin"},
        ).status_code
        == 400
    )
    assert (
        admin_client.put(
            f"{base}/{builtin['id']}",
            headers=headers,
            json={"value_type": "string"},
        ).status_code
        == 400
    )
    toggled = admin_client.put(
        f"{base}/{builtin['id']}",
        headers=headers,
        json={"config_value": "false", "remark": "临时关闭"},
    )
    assert toggled.status_code == 200, toggled.text
    assert toggled.json()["data"]["config_value"] == "false"

    with SessionLocal() as db:
        audit = db.scalar(
            select(AuditLog)
            .where(
                AuditLog.action == "system_config.update",
                AuditLog.target_id == str(builtin["id"]),
            )
            .order_by(AuditLog.id.desc())
        )
        assert audit is not None
        assert audit.actor_type == "platform_admin"
        assert audit.target_type == "system_config"
        assert "参数值 true → false" in audit.detail
        assert MERCHANT_REGISTRATION_KEY in audit.detail
        seed_builtin_configs(db)
        db.commit()
        builtin_row = db.get(SystemConfig, builtin["id"])
        assert builtin_row is not None
        assert builtin_row.is_builtin is True
        assert builtin_row.config_value == "false"
    with AdminSession() as db:
        operation = db.scalar(
            select(OperationLog)
            .where(
                OperationLog.action == "修改参数",
                OperationLog.path == f"{base}/{builtin['id']}",
            )
            .order_by(OperationLog.id.desc())
        )
        assert operation is not None
        assert operation.status == 1
        assert operation.perm_code == "system:config:edit"

    removed = admin_client.delete(f"{base}/{created_id}", headers=headers)
    assert removed.status_code == 200, removed.text
    assert admin_client.get(f"{base}/{created_id}", headers=headers).status_code == 404
    with SessionLocal() as db:
        actions = set(
            db.scalars(
                select(AuditLog.action).where(
                    AuditLog.target_type == "system_config",
                    AuditLog.target_id == str(created_id),
                )
            )
        )
        assert {"system_config.create", "system_config.update", "system_config.delete"} <= actions
        restored = db.get(SystemConfig, builtin["id"])
        assert restored is not None
        restored.config_value = "true"
        db.commit()

    with AdminSession() as db:
        menu = db.scalar(select(Menu).where(Menu.permission == "system:config:list"))
        assert menu is not None
        assert menu.path == "/system/config"
        assert menu.component == "system/config/index"
        for permission in (
            "system:config:add",
            "system:config:edit",
            "system:config:delete",
        ):
            assert db.scalar(select(Menu.id).where(Menu.permission == permission)) is not None


def test_system_config_switches_apply_across_services(admin_client, merchant_client):
    with SessionLocal() as db:
        seed_builtin_configs(db)
        for key in (MERCHANT_REGISTRATION_KEY, APP_CREATION_KEY):
            config = db.scalar(select(SystemConfig).where(SystemConfig.config_key == key))
            assert config is not None
            config.config_value = "true"
        db.commit()

    headers = _admin_login(admin_client)
    base = "/api/v1/system-configs"

    def config_for(key: str) -> dict:
        response = admin_client.get(base, headers=headers, params={"keyword": key})
        assert response.status_code == 200, response.text
        return next(
            item for item in response.json()["data"]["items"] if item["config_key"] == key
        )

    try:
        for key in (MERCHANT_REGISTRATION_KEY, APP_CREATION_KEY):
            item = config_for(key)
            off = admin_client.put(
                f"{base}/{item['id']}",
                headers=headers,
                json={"config_value": "false"},
            )
            assert off.status_code == 200, off.text
            assert off.json()["data"]["config_value"] == "false"

        site = merchant_client.get("/api/site")
        assert site.status_code == 200
        assert site.json()["features"] == {
            "allow_merchant_registration": False,
            "allow_app_creation": False,
        }
        blocked_register = merchant_client.post(
            "/api/auth/register",
            json={
                "email": f"cross-service-{uuid.uuid4().hex[:8]}@test.local",
                "password": "Register#2026",
                "display_name": "跨服务注册",
                "merchant_name": "跨服务不应创建",
            },
        )
        assert blocked_register.status_code == 403, blocked_register.text
        assert blocked_register.json()["code"] == "MERCHANT_REGISTRATION_DISABLED"

        merchant_client.cookies.clear()
        owner_login = merchant_client.post(
            "/api/auth/login",
            json={"email": "owner@split.test", "password": "Owner@123456"},
        )
        assert owner_login.status_code == 200, owner_login.text
        owner_me = owner_login.json()
        assert owner_me["features"]["allow_app_creation"] is False
        blocked_app = merchant_client.post(
            "/api/console/apps",
            headers={"X-CSRF-Token": owner_me["csrf_token"]},
            json={
                "name": "跨服务不应创建的应用",
                "allowed_channels": ["wechat_qr"],
            },
        )
        assert blocked_app.status_code == 403, blocked_app.text
        assert blocked_app.json()["code"] == "APP_CREATION_DISABLED"

        with SessionLocal() as db:
            _owner, pending_merchant = _new_owner_and_merchant(db, "关闭建应用时审批")
            db.commit()
            pending_id = pending_merchant.id
        approved = admin_client.post(
            f"/api/v1/payment-admin/merchants/{pending_id}/approve",
            headers=headers,
            json={"reason": "开关关闭期间审批仍应创建默认应用"},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["data"]["default_app_created"] is True
        with SessionLocal() as db:
            apps = list(
                db.scalars(
                    select(MerchantApp).where(MerchantApp.merchant_id == pending_id)
                )
            )
            assert len(apps) == 1
            assert apps[0].name == "默认收款应用"
    finally:
        with SessionLocal() as db:
            for key in (MERCHANT_REGISTRATION_KEY, APP_CREATION_KEY):
                config = db.scalar(
                    select(SystemConfig).where(SystemConfig.config_key == key)
                )
                if config is not None:
                    config.config_value = "true"
            db.commit()


def _new_owner_and_merchant(db, label: str):
    suffix = uuid.uuid4().hex[:8]
    owner = User(
        email=f"{label}-{suffix}@test.local",
        password_hash=business_hash_password("Owner@123456"),
        display_name=label,
        status="active",
    )
    db.add(owner)
    db.flush()
    merchant = create_merchant(db, name=f"{label}-{suffix}", owner_user_id=owner.id)
    merchant.commission_rate_bps = 0
    return owner, merchant


def _platform_paid(db, app: MerchantApp, order_no: str, amount: int, notify_url: str = ""):
    publication = db.get(AppPublication, app.id)
    payment = create_payment(
        db,
        publication,
        merchant_order_no=order_no,
        amount=amount,
        currency="CNY",
        description="platform scope",
        channel="wechat_qr",
        notify_url=notify_url,
    )
    attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
    payment = confirm_payment(
        db,
        payment,
        provider_transaction_id="platform-" + order_no,
        amount=amount,
        currency="CNY",
        attempt_public_id=attempt.public_id,
    )
    db.commit()
    return payment


def test_platform_approval_creates_default_app_idempotently(admin_client, env):
    with SessionLocal() as db:
        _owner, merchant = _new_owner_and_merchant(db, "approve-default")
        db.commit()
        merchant_id = merchant.id

    headers = _admin_login(admin_client)
    approved = admin_client.post(
        f"/api/v1/payment-admin/merchants/{merchant_id}/approve",
        headers=headers,
        json={"reason": "自动创建默认应用测试"},
    )
    assert approved.status_code == 200, approved.text
    data = approved.json()["data"]
    assert data["status"] == "active"
    assert data["default_app_created"] is True
    assert "v2" not in approved.text.lower()
    assert "旧版" not in approved.text

    with SessionLocal() as db:
        apps = list(
            db.scalars(
                select(MerchantApp)
                .where(MerchantApp.merchant_id == merchant_id)
                .order_by(MerchantApp.id)
            )
        )
        assert len(apps) == 1
        default_app = apps[0]
        assert default_app.name == "默认收款应用"
        assert default_app.status == "active"
        assert default_app.fee_bps == 38
        assert default_app.mid and default_app.mid.isdigit()
        assert default_app.key_enc
        assert db.get(AppPublication, default_app.id) is not None
        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.action == "app.create",
                AuditLog.target_id == default_app.public_id,
            )
        )
        assert audit is not None
        assert audit.actor_type == "platform_admin"
        assert audit.app_id == default_app.id
        default_id, default_public = default_app.id, default_app.public_id

    repeated = admin_client.post(
        f"/api/v1/payment-admin/merchants/{merchant_id}/approve",
        headers=headers,
        json={"reason": "重复通过"},
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["data"]["default_app_created"] is False
    with SessionLocal() as db:
        assert (
            db.scalar(
                select(func.count(MerchantApp.id)).where(
                    MerchantApp.merchant_id == merchant_id
                )
            )
            == 1
        )
        default_app = db.get(MerchantApp, default_id)
        default_app.name = "商户已改名"
        default_app.status = "disabled"
        db.commit()

    approved_again = admin_client.post(
        f"/api/v1/payment-admin/merchants/{merchant_id}/approve",
        headers=headers,
        json={"reason": "停用应用后再次启用商户"},
    )
    assert approved_again.status_code == 200, approved_again.text
    assert approved_again.json()["data"]["default_app_created"] is False

    audit_list = admin_client.get(
        "/api/v1/payment-admin/audit",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": default_public},
    )
    assert audit_list.status_code == 200, audit_list.text
    assert any(
        item["action"] == "app.create" and item["app_id"] == default_id
        for item in audit_list.json()["data"]["items"]
    )

    # A merchant-created app before approval is enough; approval must not add another.
    with SessionLocal() as db:
        _owner2, preexisting = _new_owner_and_merchant(db, "approve-existing")
        pre_app, _ = create_app(
            db,
            preexisting.id,
            {"name": "审核前自行创建", "allowed_channels": ["wechat_qr"]},
        )
        db.commit()
        pre_id, pre_public = preexisting.id, pre_app.public_id
    result = admin_client.post(
        f"/api/v1/payment-admin/merchants/{pre_id}/approve",
        headers=headers,
        json={"reason": "已有应用"},
    )
    assert result.status_code == 200, result.text
    assert result.json()["data"]["default_app_created"] is False
    with SessionLocal() as db:
        apps = list(
            db.scalars(
                select(MerchantApp).where(MerchantApp.merchant_id == pre_id)
            )
        )
        assert [app.public_id for app in apps] == [pre_public]


def test_platform_business_scope_filters_lists_and_summaries(admin_client, env):
    with SessionLocal() as db:
        _owner, merchant = _new_owner_and_merchant(db, "platform-scope")
        merchant.status = "active"
        db.commit()
        merchant_id = merchant.id
        app1, _ = create_app(
            db,
            merchant_id,
            {
                "name": "平台范围应用一",
                "allowed_channels": ["wechat_qr"],
                "allowed_domains": "merchant.test",
            },
        )
        app2, _ = create_app(
            db,
            merchant_id,
            {
                "name": "平台范围应用二",
                "allowed_channels": ["wechat_qr"],
                "allowed_domains": "merchant.test",
            },
        )
        db.commit()
        first = _platform_paid(
            db, app1, "PLATFORM-SCOPE-1", 1000, "http://merchant.test/notify"
        )
        second = _platform_paid(
            db, app2, "PLATFORM-SCOPE-2", 2000, "http://merchant.test/notify"
        )
        refund = create_refund(db, second, amount=300, reason="platform scope")
        refund.status = "succeeded"
        refund.completed_at = now_utc()
        db.add_all(
            [
                AppPushLog(
                    mid="platform-scope-app1",
                    outcome="accepted",
                    success=True,
                    response_code=1,
                    message="ok",
                    merchant_id=merchant_id,
                    app_id=app1.id,
                    payment_id=first.id,
                ),
                AppPushLog(
                    mid="platform-scope-app2",
                    outcome="accepted",
                    success=True,
                    response_code=1,
                    message="ok",
                    merchant_id=merchant_id,
                    app_id=app2.id,
                    payment_id=second.id,
                ),
                AppPushLog(
                    mid="platform-scope-unknown",
                    outcome="signature_invalid",
                    success=False,
                    response_code=-1,
                    message="bad sign",
                    merchant_id=merchant_id,
                ),
                QrCode(
                    public_id="qr_" + uuid.uuid4().hex[:12],
                    merchant_id=merchant_id,
                    app_id=app1.id,
                    name="平台应用一专属码",
                    channel="wechat_qr",
                    amount_mode="any",
                    content="",
                    decoded_text="",
                    ocr_text="",
                    image_data=b"test",
                    image_mime="image/png",
                    image_size=4,
                    image_sha256="a" * 64,
                    status="active",
                    remark="",
                ),
                QrCode(
                    public_id="qr_" + uuid.uuid4().hex[:12],
                    merchant_id=merchant_id,
                    app_id=app2.id,
                    name="平台应用二专属码",
                    channel="wechat_qr",
                    amount_mode="any",
                    content="",
                    decoded_text="",
                    ocr_text="",
                    image_data=b"test",
                    image_mime="image/png",
                    image_size=4,
                    image_sha256="b" * 64,
                    status="active",
                    remark="",
                ),
            ]
        )
        db.commit()
        app1_public, app2_public = app1.public_id, app2.public_id
        app2_fee_bps = app2.fee_bps
        app2_db_id = app2.id
        app1_qr_id = db.scalar(
            select(QrCode.id).where(
                QrCode.merchant_id == merchant_id,
                QrCode.name == "平台应用一专属码",
            )
        )
        other_owner, other_merchant = _new_owner_and_merchant(db, "platform-other")
        other_merchant.status = "active"
        other_app, _ = create_app(
            db,
            other_merchant.id,
            {"name": "平台其他商户应用", "allowed_channels": ["wechat_qr"]},
        )
        db.commit()
        other_public = other_app.public_id

    headers = _admin_login(admin_client)
    base = "/api/v1/payment-admin"
    options = admin_client.get(
        f"{base}/app-options", headers=headers, params={"merchant_id": merchant_id}
    )
    assert options.status_code == 200, options.text
    assert {item["public_id"] for item in options.json()["data"]} == {
        app1_public,
        app2_public,
    }

    all_stats = admin_client.get(
        f"{base}/statistics", headers=headers, params={"merchant_id": merchant_id, "days": 30}
    ).json()["data"]
    assert all_stats["totals"]["paid_amount"] == 3000
    scoped_stats = admin_client.get(
        f"{base}/statistics",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app2_public, "days": 30},
    ).json()["data"]
    assert scoped_stats["totals"]["paid_amount"] == 2000
    assert scoped_stats["totals"]["refund_amount"] == 300
    assert scoped_stats["totals"]["created_count"] == 1

    payments = admin_client.get(
        f"{base}/payments",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app2_public},
    ).json()["data"]
    assert payments["total"] == 1
    assert payments["items"][0]["merchant_order_no"] == "PLATFORM-SCOPE-2"
    assert payments["items"][0]["fee_bps"] == app2_fee_bps

    refunds = admin_client.get(
        f"{base}/refunds",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app2_public},
    ).json()["data"]
    assert refunds["total"] == 1
    assert refunds["items"][0]["app_public_id"] == app2_public
    assert refunds["items"][0]["app_name"] == "平台范围应用二"

    notifications = admin_client.get(
        f"{base}/notifications",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app2_public},
    ).json()["data"]
    assert notifications["total"] >= 1
    assert all(item["app_public_id"] == app2_public for item in notifications["items"])
    notification_summary = admin_client.get(
        f"{base}/notifications/summary",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app2_public},
    ).json()["data"]
    assert notification_summary["total"] == notifications["total"]

    pushes = admin_client.get(
        f"{base}/app-push",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app2_public},
    ).json()["data"]
    assert pushes["total"] == 1
    assert pushes["items"][0]["mid"] == "platform-scope-app2"
    push_summary = admin_client.get(
        f"{base}/app-push/summary",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app2_public},
    ).json()["data"]
    assert push_summary["total"] == 1
    assert push_summary["accepted"] == 1

    qrcodes = admin_client.get(
        f"{base}/qrcodes",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app2_public},
    ).json()["data"]
    assert {item["name"] for item in qrcodes} == {"平台应用二专属码"}
    assert qrcodes[0]["app_public_id"] == app2_public
    assert qrcodes[0]["app_name"] == "平台范围应用二"
    all_qrs = admin_client.get(
        f"{base}/qrcodes", headers=headers, params={"merchant_id": merchant_id}
    ).json()["data"]
    assert {item["name"] for item in all_qrs} == {"平台应用一专属码", "平台应用二专属码"}
    app1_qrs = admin_client.get(
        f"{base}/qrcodes",
        headers=headers,
        params={
            "merchant_id": merchant_id,
            "app_public_id": app1_public,
        },
    ).json()["data"]
    assert [item["name"] for item in app1_qrs] == ["平台应用一专属码"]

    image = io.BytesIO()
    Image.new("RGB", (8, 8), (255, 255, 255)).save(image, format="PNG")
    missing_app = admin_client.post(
        f"{base}/qrcodes",
        headers=headers,
        files={"file": ("qr.png", image.getvalue(), "image/png")},
        data={
            "merchant_id": str(merchant_id),
            "name": "缺少归属的二维码",
            "channel": "wechat_qr",
            "amount_mode": "any",
        },
    )
    assert missing_app.status_code == 400
    wrong_app = admin_client.post(
        f"{base}/qrcodes",
        headers=headers,
        files={"file": ("qr.png", image.getvalue(), "image/png")},
        data={
            "merchant_id": str(merchant_id),
            "app_public_id": other_public,
            "name": "跨商户归属",
            "channel": "wechat_qr",
            "amount_mode": "any",
        },
    )
    assert wrong_app.status_code == 404

    moved = admin_client.patch(
        f"{base}/qrcodes/{app1_qr_id}",
        headers=headers,
        json={"app_public_id": app2_public},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["data"]["qrcode"]["app_public_id"] == app2_public
    assert moved.json()["data"]["qrcode"]["app_name"] == "平台范围应用二"
    assert admin_client.get(
        f"{base}/qrcodes",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": app1_public},
    ).json()["data"] == []
    with SessionLocal() as db:
        audit = db.scalar(
            select(AuditLog)
            .where(
                AuditLog.action == "qrcode.update",
                AuditLog.app_id == app2_db_id,
            )
            .order_by(AuditLog.id.desc())
        )
        assert audit is not None
        assert "平台范围应用一 -> 平台范围应用二" in audit.detail
    cleared = admin_client.patch(
        f"{base}/qrcodes/{app1_qr_id}",
        headers=headers,
        json={"app_public_id": None},
    )
    assert cleared.status_code == 400
    cross_tenant = admin_client.patch(
        f"{base}/qrcodes/{app1_qr_id}",
        headers=headers,
        json={"app_public_id": other_public},
    )
    assert cross_tenant.status_code == 404

    mismatch = admin_client.get(
        f"{base}/payments",
        headers=headers,
        params={"merchant_id": merchant_id, "app_public_id": other_public},
    )
    assert mismatch.status_code == 404


def _new_wallet_merchant(*, status: str = "active"):
    suffix = uuid.uuid4().hex[:8]
    db = SessionLocal()
    try:
        owner = User(
            email=f"wallet-{suffix}@test.local",
            password_hash=business_hash_password("Merchant@123456"),
            display_name=f"钱包商户{suffix}",
            status="active",
        )
        db.add(owner)
        db.flush()
        merchant = create_merchant(db, name=f"钱包测试商户{suffix}", owner_user_id=owner.id)
        merchant.status = status
        if status == "active":
            merchant.approved_at = now_utc()
        db.flush()
        app = None
        if status == "active":
            app, _ = create_app(
                db,
                merchant.id,
                {
                    "name": f"钱包测试应用{suffix}",
                    "status": "active",
                    "allowed_channels": ["wechat_qr"],
                    "fee_bps": 0,
                    "timeout_minutes": 5,
                },
            )
        db.commit()
        return {"merchant_id": merchant.id, "app_id": app.id if app else None}
    finally:
        db.close()


def test_recharge_settings_and_manual_credit(admin_client, env):
    headers = _admin_login(admin_client)
    target = _new_wallet_merchant()
    collector = _new_wallet_merchant()
    payload = {
        "enabled": True,
        "collector_merchant_id": collector["merchant_id"],
        "collector_app_id": collector["app_id"],
        "preset_amounts": [5000, 10000],
        "custom_amount_enabled": False,
        "min_amount": 5000,
        "max_amount": 10000,
    }
    saved = admin_client.put(
        "/api/v1/payment-admin/recharge-settings", json=payload, headers=headers
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["available"] is True
    detail = admin_client.get("/api/v1/payment-admin/recharge-settings", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["preset_amounts"] == [5000, 10000]

    recharge_body = {
        "amount": 500,
        "reason": "线下转账",
        "evidence_no": "BANK-001",
        "request_id": "req-1",
    }
    first = admin_client.post(
        f"/api/v1/payment-admin/wallets/{target['merchant_id']}/manual-recharge",
        json=recharge_body,
        headers=headers,
    )
    assert first.status_code == 200, first.text
    assert first.json()["data"]["balance"] == 500
    repeat = admin_client.post(
        f"/api/v1/payment-admin/wallets/{target['merchant_id']}/manual-recharge",
        json=recharge_body,
        headers=headers,
    )
    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["data"]["balance"] == 500

    gift = admin_client.post(
        f"/api/v1/payment-admin/wallets/{target['merchant_id']}/manual-gift",
        json={"amount": 300, "reason": "接口对接支持", "request_id": "req-2"},
        headers=headers,
    )
    assert gift.status_code == 200, gift.text
    assert gift.json()["data"]["balance"] == 800

    ledger = admin_client.get(
        f"/api/v1/payment-admin/wallets/{target['merchant_id']}/ledger",
        headers=headers,
    )
    assert ledger.status_code == 200
    assert ledger.json()["data"]["total"] == 2
    types = {item["bill_type"] for item in ledger.json()["data"]["items"]}
    assert types == {"admin_recharge", "admin_gift"}

    db = SessionLocal()
    try:
        entries = list(
            db.scalars(
                select(WalletLedger).where(WalletLedger.merchant_id == target["merchant_id"])
            )
        )
        assert len(entries) == 2
        assert all(entry.operator_name for entry in entries)
    finally:
        db.close()


def test_approval_grants_initial_gift_once(admin_client, env):
    headers = _admin_login(admin_client)
    merchant = _new_wallet_merchant(status="pending")
    first = admin_client.post(
        f"/api/v1/payment-admin/merchants/{merchant['merchant_id']}/approve",
        json={"reason": "审核通过"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    wallet = admin_client.get(
        f"/api/v1/payment-admin/wallets/{merchant['merchant_id']}/ledger",
        headers=headers,
    )
    assert wallet.status_code == 200
    assert wallet.json()["data"]["total"] == 1
    assert wallet.json()["data"]["items"][0]["bill_type"] == "system_gift"
    assert wallet.json()["data"]["items"][0]["amount"] == 1000

    second = admin_client.post(
        f"/api/v1/payment-admin/merchants/{merchant['merchant_id']}/approve",
        json={"reason": "再次审核"},
        headers=headers,
    )
    assert second.status_code == 200, second.text
    wallet = admin_client.get(
        f"/api/v1/payment-admin/wallets/{merchant['merchant_id']}/ledger",
        headers=headers,
    )
    assert wallet.json()["data"]["total"] == 1


def test_update_commission_rate_republishes_merchant_apps(admin_client, env):
    headers = _admin_login(admin_client)
    with SessionLocal() as db:
        _owner, merchant = _new_owner_and_merchant(db, "rate")
        merchant.status = "active"
        db.commit()
        app, _ = create_app(
            db,
            merchant.id,
            {"name": "费率应用", "allowed_channels": ["wechat_qr"]},
        )
        db.commit()
        merchant_id = merchant.id
        app_id = app.id
    response = admin_client.patch(
        f"/api/v1/payment-admin/merchants/{merchant_id}/commission-rate",
        json={"commission_rate_bps": 150},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["commission_rate_bps"] == 150
    with SessionLocal() as db:
        publication = db.get(AppPublication, app_id)
        assert publication is not None
        assert json.loads(publication.snapshot)["commission_rate_bps"] == 150
    invalid = admin_client.patch(
        f"/api/v1/payment-admin/merchants/{merchant_id}/commission-rate",
        json={"commission_rate_bps": 6000},
        headers=headers,
    )
    assert invalid.status_code == 400


def test_recharge_settings_rejects_invalid_collector(admin_client, env):
    headers = _admin_login(admin_client)
    first = _new_wallet_merchant()
    second = _new_wallet_merchant()
    base = {
        "enabled": True,
        "collector_merchant_id": first["merchant_id"],
        "collector_app_id": first["app_id"],
        "preset_amounts": [5000],
        "custom_amount_enabled": False,
        "min_amount": 5000,
        "max_amount": 5000,
    }
    missing = admin_client.put(
        "/api/v1/payment-admin/recharge-settings",
        json={**base, "collector_merchant_id": 999999},
        headers=headers,
    )
    assert missing.status_code == 400
    wrong_app = admin_client.put(
        "/api/v1/payment-admin/recharge-settings",
        json={**base, "collector_app_id": second["app_id"]},
        headers=headers,
    )
    assert wrong_app.status_code == 400
    with SessionLocal() as db:
        merchant = db.get(Merchant, first["merchant_id"])
        merchant.status = "suspended"
        db.commit()
    suspended = admin_client.put(
        "/api/v1/payment-admin/recharge-settings", json=base, headers=headers
    )
    assert suspended.status_code == 400
