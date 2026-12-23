from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

_RESERVED_FIRST_SEGMENTS = {"api", "docs", "redoc", "openapi.json", "health", "ready", "assets"}


def mount_platform_frontend(app: FastAPI, dist_dir: Path) -> bool:
    """Serve the built Vue SPA from the platform-admin backend port."""
    dist = Path(dist_dir).resolve()
    index = dist / "index.html"
    if not index.is_file():
        return False

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="platform-admin-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str):
        if full_path.split("/", 1)[0] in _RESERVED_FIRST_SEGMENTS:
            raise HTTPException(status_code=404)
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist)
        except ValueError as exc:
            raise HTTPException(status_code=404) from exc
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        if "." in full_path.rsplit("/", 1)[-1]:
            raise HTTPException(status_code=404)
        return FileResponse(index)

    return True
