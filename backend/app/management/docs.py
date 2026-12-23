from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.core.config import get_settings
from app.core.errors import not_found

router = APIRouter(prefix="/api/integration-docs")

# 文档内容只来自仓库 docs/ 下的 Markdown 文件；这里只控制哪些文件对外公开及顺序。
PUBLIC_DOCS = [
    ("legacy-api", 1),
    ("api-v1", 2),
]


def _doc_path(slug: str) -> Path:
    allowed = {name for name, _order in PUBLIC_DOCS}
    if slug not in allowed:
        raise not_found("文档不存在")
    path = get_settings().docs_path / f"{slug}.md"
    if not path.is_file():
        raise not_found("文档不存在")
    return path


def _extract_meta(text: str) -> tuple[str, str]:
    lines = text.splitlines()
    title = ""
    title_index = -1
    for index, line in enumerate(lines):
        if line.startswith("# "):
            title = line[2:].strip()
            title_index = index
            break
    summary_lines: list[str] = []
    started = False
    for line in lines[title_index + 1 :]:
        stripped = line.strip()
        if not started:
            if not stripped:
                continue
            if stripped.startswith(("#", "```", ">", "|", "---")):
                continue
            started = True
        if not stripped or stripped.startswith(("#", "```", "|", "---")):
            break
        summary_lines.append(stripped)
    summary = " ".join(summary_lines)
    summary = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", summary)
    summary = summary.replace("**", "").replace("`", "").replace("*", "")
    summary = re.sub(r"\s+", " ", summary).strip()
    if len(summary) > 190:
        summary = summary[:187].rstrip() + "…"
    return title or "接口文档", summary


def _load(slug: str) -> tuple[Path, str, str, str]:
    path = _doc_path(slug)
    text = path.read_text(encoding="utf-8")
    title, summary = _extract_meta(text)
    return path, text, title, summary


@router.get("")
def list_docs():
    items = []
    for slug, order in sorted(PUBLIC_DOCS, key=lambda item: item[1]):
        path, _text, title, summary = _load(slug)
        items.append(
            {
                "slug": slug,
                "title": title,
                "summary": summary,
                "order": order,
                "updated_at": path.stat().st_mtime,
            }
        )
    return {"items": items}


@router.get("/{slug}")
def get_doc(slug: str):
    path, text, title, summary = _load(slug)
    return {
        "slug": slug,
        "title": title,
        "summary": summary,
        "markdown": text,
        "updated_at": path.stat().st_mtime,
    }


@router.get("/{slug}/raw", response_class=PlainTextResponse)
def get_doc_raw(slug: str):
    _path, text, _title, _summary = _load(slug)
    return PlainTextResponse(
        text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'inline; filename="{slug}.md"'},
    )
