from __future__ import annotations

from pathlib import Path

BANNED_WORDS = ("旧版", "新版", "V1", "api-v1")


def test_public_docs_are_served_from_markdown_single_source(management):
    listing = management.get("/api/integration-docs")
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert [item["slug"] for item in items] == ["api"]
    assert items[0]["title"] == "接口文档"
    assert items[0]["summary"]

    root = Path(__file__).resolve().parents[2] / "docs"
    source = (root / "api.md").read_text(encoding="utf-8")
    response = management.get("/api/integration-docs/api")
    assert response.status_code == 200
    body = response.json()
    assert body["markdown"] == source
    assert "## 接入示例" in body["markdown"]
    assert "## 最短接入路径" in body["markdown"]
    assert "returnUrl" in body["markdown"]
    raw = management.get("/api/integration-docs/api/raw")
    assert raw.status_code == 200
    assert raw.text == source
    assert raw.headers["content-type"].startswith("text/markdown")


def test_removed_or_unknown_docs_are_not_exposed(management):
    for slug in ("api-v1", "architecture", "../README", "README"):
        assert management.get(f"/api/integration-docs/{slug}").status_code == 404
    assert management.get("/api/integration-docs/architecture/raw").status_code == 404


def test_public_doc_describes_single_interface_flow(management):
    text = management.get("/api/integration-docs/api").json()["markdown"]
    assert "budpay.apk" in text
    assert "[工具下载](/downloads)" in text
    assert "监控端配置" in text
    assert "配置二维码和配置字符串" in text
    assert "监控端上报用于确认通过 `/createOrder` 创建的支付单" in text
    assert "不处理 QQ 钱包" in text
    for word in BANNED_WORDS:
        assert word not in text, f"接口文档出现了已废弃表述：{word}"


def test_public_docs_do_not_expose_internal_organization(management):
    text = management.get("/api/integration-docs/api").json()["markdown"]
    for internal in (
        "平台运营后台",
        "平台管理员",
        "worker",
        "后台任务进程",
        "本地内置",
        "生产模式",
        "代码仓库",
        "发布新版本",
    ):
        assert internal not in text, f"接口文档暴露了内部表述：{internal}"
