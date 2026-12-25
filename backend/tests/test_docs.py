from __future__ import annotations

import re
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
    assert "## 5. 接入示例" in body["markdown"]
    assert "## 1. 接入前准备" in body["markdown"]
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
    assert "监控端上报用于确认通过 `/pay/createOrder` 创建的支付单" in text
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


def test_public_doc_uses_numbered_sections_and_documents_each_endpoint(management):
    text = management.get("/api/integration-docs/api").json()["markdown"]
    headings = [
        line for line in text.splitlines() if line.startswith(("## ", "### "))
    ]
    assert headings
    for heading in headings:
        assert re.match(r"^#{2,3} \d+(?:\.\d+)?\.?\s+\S", heading), heading

    assert "## 端点" not in text
    for path in (
        "/pay/createOrder",
        "/pay/getOrder",
        "/pay/payInfo",
        "/pay/getPayUrl",
    ):
        assert f"`{path}`" in text
    for removed in (
        "`/createOrder`",
        "`/getOrder`",
        "`/checkOrder`",
        "`/pay/checkOrder`",
        "`/pay/payinfo`",
        "`/getpayurl`",
    ):
        assert removed not in text

    sections = {}
    current = ""
    for line in text.splitlines():
        if line.startswith("### "):
            current = line
            sections[current] = []
        elif current:
            sections[current].append(line)
    content = {key: "\n".join(value) for key, value in sections.items()}
    create = content["### 3.1 创建支付"]
    assert "POST /pay/createOrder" in create
    assert "application/x-www-form-urlencoded" in create
    assert "application/json" in create
    assert "成功响应" in create and "失败响应" in create
    query = content["### 3.2 查询支付"]
    assert "GET /pay/getOrder" in query
    assert "待付款响应" in query and "失败响应" in query
    assert "returnUrl" in query
    checkout = content["### 3.3 托管收银台跳转"]
    assert "GET /pay/payInfo" in checkout
    assert "302" in checkout and "404" in checkout
    gateway = content["### 3.4 获取网关主机"]
    assert "GET /pay/getPayUrl" in gateway
    assert "响应示例" in gateway
    assert "每行一个主机" in gateway
    assert "随机选择" in gateway
