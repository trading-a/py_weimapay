from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.core.config import get_settings

logger = logging.getLogger("weimapay.management.downloads")
router = APIRouter()


@dataclass(frozen=True)
class DownloadAsset:
    filename: str
    title: str
    kind: str
    description: str
    version: str
    media_type: str


# 文件名和下载地址保持不变；这里只登记用途，三个文件本身保持原样。
DOWNLOADS = (
    DownloadAsset(
        filename="budpay.apk",
        title="免签监控端",
        kind="安卓到账监控端",
        description="安装在商户专用安卓手机上，接收微信、支付宝到账通知并向平台上报，用于到账确认。",
        version="21.3.9",
        media_type="application/vnd.android.package-archive",
    ),
    DownloadAsset(
        filename="屏幕永亮.apk",
        title="屏幕永亮",
        kind="挂机辅助工具",
        description="可选的屏幕常亮、CPU 唤醒工具，用于保持挂机手机运行；不参与支付确认。",
        version="3.0.9.4",
        media_type="application/vnd.android.package-archive",
    ),
    DownloadAsset(
        filename="demo.zip",
        title="PHP 通用支付插件",
        kind="接入示例",
        description="PHP 8 接入示例：创建订单、异步通知、主动查询、返回页和幂等入账，默认 SQLite/PDO。",
        version="2.0",
        media_type="application/zip",
    ),
)


def _asset(filename: str) -> DownloadAsset | None:
    return next((item for item in DOWNLOADS if item.filename == filename), None)


def _path(asset: DownloadAsset) -> Path:
    return get_settings().downloads_path / asset.filename


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@router.get("/api/downloads")
def list_downloads():
    items = []
    for asset in DOWNLOADS:
        path = _path(asset)
        if not path.is_file():
            logger.error("download asset is missing: %s", path)
            raise HTTPException(status_code=503, detail="下载资源未就绪")
        items.append(
            {
                "filename": asset.filename,
                "title": asset.title,
                "kind": asset.kind,
                "description": asset.description,
                "version": asset.version,
                "size": path.stat().st_size,
                "sha256": _sha256(path),
                "url": f"/download/{quote(asset.filename, safe='')}",
            }
        )
    return {"items": items}


@router.api_route("/download/{filename}", methods=["GET", "HEAD"])
def download_file(filename: str):
    asset = _asset(filename)
    path = _path(asset) if asset is not None else None
    if asset is None or path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="下载文件不存在")
    cache_control = "no-cache" if asset.filename == "demo.zip" else "public, max-age=3600"
    return FileResponse(
        path,
        media_type=asset.media_type,
        filename=asset.filename,
        headers={"Cache-Control": cache_control},
    )
