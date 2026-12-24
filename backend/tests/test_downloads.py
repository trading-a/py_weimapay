from __future__ import annotations

import hashlib
from pathlib import Path

from app.core.config import get_settings


ROOT = Path(__file__).resolve().parents[2]
EXPECTED = {
    "budpay.apk": {
        "sha256": "0dbfa6fb9de098d2ad6ec5fa529450d8ade0b1a4a836ab8d56b5626003b2b09a",
        "size": 2344368,
        "type": "application/vnd.android.package-archive",
    },
    "demo.zip": {
        "sha256": "cb4658ba12170eadfc704b9324eb02b38dcfc8c048824da446dc3e3604f15b5f",
        "size": 229526,
        "type": "application/zip",
    },
    "屏幕永亮.apk": {
        "sha256": "76cc89795826b5d6873b0ccc168afa68300be4c3f9c8bfbcca3b03ee081e0f9c",
        "size": 1602769,
        "type": "application/vnd.android.package-archive",
    },
}


def test_download_manifest_and_files_are_unchanged(management):
    response = management.get("/api/downloads")
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["filename"] for item in items] == ["budpay.apk", "屏幕永亮.apk", "demo.zip"]
    assert all(item["title"] and item["description"] and item["version"] for item in items)
    assert all(item["url"].startswith("/download/") for item in items)
    for item in items:
        expected = EXPECTED[item["filename"]]
        assert item["size"] == expected["size"]
        assert item["sha256"] == expected["sha256"]

        path = ROOT / "downloads" / item["filename"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected["sha256"]
        downloaded = management.get(item["url"])
        assert downloaded.status_code == 200
        assert downloaded.content == path.read_bytes()
        assert downloaded.headers["content-type"].startswith(expected["type"])
        assert downloaded.headers["content-disposition"].startswith("attachment;")
        assert "max-age=3600" in downloaded.headers["cache-control"]

        head = management.head(item["url"])
        assert head.status_code == 200
        assert head.content == b""


def test_download_route_rejects_unknown_or_traversal_names(management):
    assert management.get("/download/not-there.apk").status_code == 404
    assert management.get("/download/%2e%2e%2fREADME.md").status_code == 404
    assert management.get("/download/%2e%2e%2fbackend%2fapp%2fmain.py").status_code == 404


def test_download_manifest_reports_missing_assets(management, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "downloads_dir", str(tmp_path))
    response = management.get("/api/downloads")
    assert response.status_code == 503
    assert response.json()["message"] == "下载资源未就绪"
