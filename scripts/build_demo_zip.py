from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples" / "php-demo"
DESTINATION = ROOT / "downloads" / "demo.zip"
ARCHIVE_PREFIX = "weimapay-php-demo"
FIXED_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
EXCLUDED_NAMES = {".DS_Store", "Thumbs.db"}
EXCLUDED_SUFFIXES = {".sqlite", ".sqlite3", ".db", ".log"}


def source_files() -> list[tuple[Path, Path]]:
    files: list[tuple[Path, Path]] = []
    for path in sorted(SOURCE.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(SOURCE)
        if any(part in EXCLUDED_NAMES for part in relative.parts):
            continue
        if relative.parts and relative.parts[0] == "data" and path.suffix in EXCLUDED_SUFFIXES:
            continue
        files.append((path, relative))
    return files


def build() -> Path:
    if not SOURCE.is_dir():
        raise SystemExit(f"示例源码目录不存在：{SOURCE}")
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    temporary = DESTINATION.with_suffix(".zip.tmp")
    files = source_files()
    with ZipFile(temporary, "w", ZIP_DEFLATED, compresslevel=9) as archive:
        for path, relative in files:
            arcname = f"{ARCHIVE_PREFIX}/{relative.as_posix()}"
            info = ZipInfo(arcname, date_time=FIXED_TIMESTAMP)
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(
                info,
                path.read_bytes(),
                compress_type=ZIP_DEFLATED,
                compresslevel=9,
            )
    temporary.replace(DESTINATION)
    digest = hashlib.sha256(DESTINATION.read_bytes()).hexdigest()
    print(f"built {DESTINATION.relative_to(ROOT)}: {len(files)} files, {DESTINATION.stat().st_size} bytes")
    print(f"sha256 {digest}")
    return DESTINATION


if __name__ == "__main__":
    try:
        build()
    except OSError as exc:
        print(f"构建失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc
