from __future__ import annotations

import io

import qrcode
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.timeutil import now_utc
from app.management.main import app as management_app
from app.models import MerchantMember, QrCode, User
from app.services.auth import hash_password
from app.services.control import create_merchant
from conftest import login


def _qr_png(text: str = "wxp://weimapay-test-qr") -> bytes:
    image = qrcode.make(text)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _headers(me: dict) -> dict[str, str]:
    return {"X-CSRF-Token": me["csrf_token"]}


def test_owner_uploads_edits_and_deletes_qrcode(management, data, monkeypatch):
    calls = []

    def fake_recognize(image_bytes: bytes, filename: str = "qrcode.png"):
        calls.append(filename)
        return {
            "available": True,
            "recognized": True,
            "decoded_text": "wxp://weimapay-test-qr",
            "ocr_text": "示例收款码\n仅用于测试",
            "lines": [],
            "warning": "",
        }

    monkeypatch.setattr("app.services.qrcodes.recognize_image", fake_recognize)
    me = login(management, data["merchant_email"], data["merchant_password"])
    png = _qr_png()
    response = management.post(
        "/api/console/qrcodes",
        headers=_headers(me),
        files={"file": ("store-qr.png", png, "image/png")},
        data={
            "name": "前台门店收款码",
            "channel": "wechat_qr",
            "amount_mode": "any",
            "content": "",
            "remark": "前台上传",
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    qr = result["qrcode"]
    assert qr["name"] == "前台门店收款码"
    assert qr["content"] == "wxp://weimapay-test-qr"
    assert qr["decoded_text"] == "wxp://weimapay-test-qr"
    assert qr["ocr_text"] == "示例收款码\n仅用于测试"
    assert qr["amount_mode"] == "any"
    assert result["recognition"]["recognized"] is True
    assert len(calls) == 1

    listing = management.get("/api/console/qrcodes").json()
    assert listing["summary"] == {"total": 1, "active": 1, "fixed": 0, "recognized": 1}
    assert listing["items"][0]["image_url"].startswith("/api/console/qrcodes/")

    image_response = management.get(qr["image_url"])
    assert image_response.status_code == 200
    assert image_response.headers["content-type"] == "image/png"
    assert image_response.content.startswith(b"\x89PNG")

    patched = management.patch(
        f"/api/console/qrcodes/{qr['id']}",
        headers=_headers(me),
        json={
            "name": "门店固定金额码",
            "amount_mode": "fixed",
            "fixed_amount": 1880,
            "content": "手动核对后的内容",
            "remark": "修改后",
            "status": "disabled",
        },
    )
    assert patched.status_code == 200, patched.text
    qr2 = patched.json()["qrcode"]
    assert qr2["fixed_amount"] == 1880
    assert qr2["content"] == "手动核对后的内容"
    assert qr2["status"] == "disabled"
    summary2 = management.get("/api/console/qrcodes", params={"status": "disabled"}).json()
    assert summary2["summary"] == {"total": 1, "active": 0, "fixed": 1, "recognized": 1}

    # 替换图片时，重新识别结果会更新 decoded/ocr，但不会覆盖人工填写的内容。
    monkeypatch.setattr(
        "app.services.qrcodes.recognize_image",
        lambda *_args, **_kwargs: {
            "available": True,
            "recognized": True,
            "decoded_text": "https://pay.example.test/new-qr",
            "ocr_text": "新二维码文字",
            "lines": [],
            "warning": "",
        },
    )
    replaced = management.post(
        f"/api/console/qrcodes/{qr['id']}/image",
        headers=_headers(me),
        files={"file": ("new.png", _qr_png("https://pay.example.test/new-qr"), "image/png")},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["qrcode"]["decoded_text"] == "https://pay.example.test/new-qr"
    assert replaced.json()["qrcode"]["content"] == "手动核对后的内容"

    ran = management.post(f"/api/console/qrcodes/{qr['id']}/recognize", headers=_headers(me))
    assert ran.status_code == 200
    deleted = management.delete(f"/api/console/qrcodes/{qr['id']}", headers=_headers(me))
    assert deleted.status_code == 200
    assert management.get("/api/console/qrcodes").json()["items"] == []
    db = SessionLocal()
    try:
        assert db.scalar(select(QrCode)) is None
    finally:
        db.close()


def test_qrcode_permissions_image_validation_and_ocr_outage(management, data, monkeypatch):
    monkeypatch.setattr(
        "app.services.qrcodes.recognize_image",
        lambda *_args, **_kwargs: {
            "available": False,
            "recognized": False,
            "decoded_text": "",
            "ocr_text": "",
            "lines": [],
            "warning": "OCR 服务暂不可用，可手动填写内容",
        },
    )
    owner = login(management, data["merchant_email"], data["merchant_password"])
    bad = management.post(
        "/api/console/qrcodes",
        headers=_headers(owner),
        files={"file": ("not-image.png", b"this is not an image", "image/png")},
        data={"name": "坏图片", "channel": "wechat_qr", "amount_mode": "any"},
    )
    assert bad.status_code == 400
    no_csrf = management.post(
        "/api/console/qrcodes",
        files={"file": ("qr.png", _qr_png(), "image/png")},
        data={"name": "无令牌", "channel": "wechat_qr", "amount_mode": "any"},
    )
    assert no_csrf.status_code == 403
    created = management.post(
        "/api/console/qrcodes",
        headers=_headers(owner),
        files={"file": ("qr.png", _qr_png(), "image/png")},
        data={"name": "OCR不可用的码", "channel": "wechat_qr", "amount_mode": "any"},
    )
    assert created.status_code == 200, created.text
    assert created.json()["qrcode"]["decoded_text"] == ""
    assert "OCR 服务暂不可用" in created.json()["recognition"]["warning"]
    qr_id = created.json()["qrcode"]["id"]

    # 只读成员的会话：可以查看，不可以新增。
    db = SessionLocal()
    try:
        viewer = User(
            email="viewer@test.local",
            password_hash=hash_password("Viewer@123456"),
            display_name="只读成员",
            status="active",
        )
        db.add(viewer)
        db.flush()
        db.add(MerchantMember(user_id=viewer.id, merchant_id=data["merchant_id"], role="viewer"))
        db.commit()
    finally:
        db.close()
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as viewer_client:
        viewer_me = login(viewer_client, "viewer@test.local", "Viewer@123456")
        assert viewer_client.get("/api/console/qrcodes").status_code == 200
        denied = viewer_client.post(
            "/api/console/qrcodes",
            headers=_headers(viewer_me),
            files={"file": ("qr.png", _qr_png(), "image/png")},
            data={"name": "越权", "channel": "wechat_qr", "amount_mode": "any"},
        )
        assert denied.status_code == 403

    # 另一个商户的用户看不到该二维码和图片。
    db = SessionLocal()
    try:
        other = User(
            email="other-qr@test.local",
            password_hash=hash_password("OtherUser@123456"),
            display_name="其他商户",
            status="active",
        )
        db.add(other)
        db.flush()
        merchant, _ = create_merchant(db, name="其他二维码商户", owner_user_id=other.id)
        merchant.status = "active"
        db.commit()
    finally:
        db.close()
    with TestClient(management_app, base_url="http://127.0.0.1:8000") as other_client:
        other_me = login(other_client, "other-qr@test.local", "OtherUser@123456")
        assert other_client.get("/api/console/qrcodes").json()["items"] == []
        assert other_client.get("/api/console/qrcodes", params={"q": "OCR"}).json()["items"] == []
        assert other_client.get(f"/api/console/qrcodes/{qr_id}/image").status_code == 404
        assert other_client.delete(f"/api/console/qrcodes/{qr_id}", headers=_headers(other_me)).status_code == 404

