from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from admin_framework.db.session import SessionLocal as AdminSession
from admin_framework.models.menu import Menu
from app.core.db import SessionLocal
from app.core.frontend_host import mount_spa_frontend
from app.core.timeutil import now_utc
from app.models import (
    AppPushLog,
    AuditLog,
    BrowserSession,
    NotificationAttempt,
    NotificationJob,
    User,
)


def _admin_login(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin@weimapay.local", "password": "Admin@123456"},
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
    assert not any(item.startswith("platform:") for item in me["permissions"])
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
            legacy_type=1,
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
    assert "md5(type + price + t + legacy_key)" in protocol.json()["data"]["markdown"]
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
            mode="legacy",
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
                request_headers='{"User-Agent":"Weimapay-Legacy/1.0"}',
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
    assert owner["membership_count"] == 1
    assert owner["memberships"][0]["merchant_id"] == env["merchant_id"]
    assert owner["memberships"][0]["merchant_name"] == "拆分测试商户"
    assert owner["memberships"][0]["role"] == "owner"
    # 仅有平台入口标记、没有商户成员关系的账号不属于商户用户。
    assert all(item["email"] != env["marker_email"] for item in items)

    by_keyword = admin_client.get(
        "/api/v1/payment-admin/merchant-users",
        headers=headers,
        params={"q": "拆分测试"},
    )
    assert by_keyword.status_code == 200, by_keyword.text
    assert [item["email"] for item in by_keyword.json()["data"]["items"]] == ["owner@split.test"]
    by_role = admin_client.get(
        "/api/v1/payment-admin/merchant-users",
        headers=headers,
        params={"role": "finance"},
    )
    assert by_role.status_code == 200
    assert all(
        membership["role"] == "finance"
        for item in by_role.json()["data"]["items"]
        for membership in item["memberships"]
    )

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
    assert disabled.json()["data"]["membership_count"] == 1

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
