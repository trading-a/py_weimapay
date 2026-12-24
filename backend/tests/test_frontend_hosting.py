from __future__ import annotations

from fastapi.testclient import TestClient

from app.management.main import create_app


def test_management_frontend_single_port_and_route_boundaries(tmp_path):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    index_html = '<!doctype html><html><body><div id="app"></div></body></html>'
    (dist / "index.html").write_text(index_html, encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    (assets / "index-demo.js").write_text("console.log('merchant')", encoding="utf-8")

    app = create_app(frontend_dist=dist)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        for spa_path in ("/", "/console", "/docs/legacy-api", "/downloads", "/console/payments/example"):
            response = client.get(spa_path)
            assert response.status_code == 200
            assert response.text == index_html

        head = client.head("/console")
        assert head.status_code == 200
        assert head.content == b""
        assert client.get("/favicon.svg").text == "<svg></svg>"
        assert "merchant" in client.get("/assets/index-demo.js").text

        docs = client.get("/api/integration-docs")
        assert docs.status_code == 200
        assert docs.json()["items"]
        assert client.get("/healthz").json() == {"status": "ok", "service": "management"}

        assert client.get("/api").status_code == 404
        assert client.get("/api/").status_code == 404
        assert client.get("/api/v1/missing").status_code == 404
        assert client.get("/healthz/extra").status_code == 404
        assert client.get("/readyz/extra").status_code == 404
        assert client.get("/assets/missing.js").status_code == 404
        assert client.get("/favicon.ico").status_code == 404
        assert client.get("/missing.png").status_code == 404
        assert client.get("/%2e%2e/README.md").status_code == 404
        assert client.get("/%2e%2e%2fREADME.md").status_code == 404

    unbuilt_app = create_app(frontend_dist=tmp_path / "missing-dist")
    with TestClient(unbuilt_app, base_url="http://127.0.0.1:8000") as client:
        fallback = client.get("/")
        assert fallback.status_code == 200
        assert "管理前端尚未构建" in fallback.text
