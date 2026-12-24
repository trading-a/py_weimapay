from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


def mount_spa_frontend(
    app: FastAPI,
    dist_dir: Path,
    *,
    reserved_first_segments: Iterable[str],
) -> bool:
    """Serve a built Vue SPA and its assets from the API's own port."""
    dist = Path(dist_dir).resolve()
    index = dist / "index.html"
    if not index.is_file():
        return False

    reserved = frozenset(reserved_first_segments) | {"assets"}
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="frontend-assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend(full_path: str):
        if full_path:
            if full_path.split("/", 1)[0] in reserved:
                raise HTTPException(status_code=404)
            candidate = (dist / full_path).resolve()
            try:
                candidate.relative_to(dist)
            except ValueError as exc:
                raise HTTPException(status_code=404) from exc
            if candidate.is_file():
                return FileResponse(candidate)
            if "." in full_path.rsplit("/", 1)[-1]:
                raise HTTPException(status_code=404)
        return FileResponse(index)

    return True
