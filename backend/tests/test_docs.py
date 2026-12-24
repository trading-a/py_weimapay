from __future__ import annotations

from pathlib import Path


def test_public_docs_are_served_from_markdown_single_source(management):
    listing = management.get("/api/integration-docs")
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert [item["slug"] for item in items] == ["legacy-api", "api-v1"]
    assert items[0]["title"] == "旧商户接口兼容说明"
    assert items[1]["title"] == "V1 商户接口说明"
    assert all(item["summary"] for item in items)

    root = Path(__file__).resolve().parents[2] / "docs"
    for slug in ("legacy-api", "api-v1"):
        response = management.get(f"/api/integration-docs/{slug}")
        assert response.status_code == 200
        body = response.json()
        source = (root / f"{slug}.md").read_text(encoding="utf-8")
        assert body["markdown"] == source
        assert "## 接入示例" in body["markdown"]
        assert "## 新商户先看：支付原理与完整流程" in body["markdown"]
        assert "return_url" in body["markdown"] or "returnUrl" in body["markdown"]
        raw = management.get(f"/api/integration-docs/{slug}/raw")
        assert raw.status_code == 200
        assert raw.text == source
        assert raw.headers["content-type"].startswith("text/markdown")


def test_private_or_unknown_markdown_is_not_exposed(management):
    # 内部文档、路径穿越和未知 slug 都不能通过公开文档接口读取。
    for slug in ("architecture", "../README", "README"):
        response = management.get(f"/api/integration-docs/{slug}")
        assert response.status_code == 404
    assert management.get("/api/integration-docs/architecture/raw").status_code == 404


def test_public_docs_explain_monitor_flow_and_download_center(management):
    legacy = management.get("/api/integration-docs/legacy-api").json()["markdown"]
    assert "budpay.apk" in legacy
    assert "[下载中心](/downloads)" in legacy
    assert "监控端配置" in legacy
    assert "配置二维码和配置字符串" in legacy
    assert "只适用于旧版 `/createOrder`" in legacy
    assert "不处理 QQ 钱包，也不能确认 V1 支付单" in legacy

    v1 = management.get("/api/integration-docs/api-v1").json()["markdown"]
    assert "V1 支付不使用 `budpay.apk`" in v1
    assert "不能靠监控端心跳、页面跳转或通知截图确认" in v1
