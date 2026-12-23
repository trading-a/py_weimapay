"""对配置的数据库执行只读结构检查，供多数据库验证使用。

不会创建数据库或迁移。示例：
    WM_DATABASE_URL=mysql+pymysql://.../py_weimapay_test python scripts/check_databases.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import inspect  # noqa: E402

from app.core.db import engine  # noqa: E402
from app.models import ALL_CONTROL_TABLES, ALL_GATEWAY_TABLES  # noqa: E402


def main() -> int:
    try:
        inspector = inspect(engine)
        names = set(inspector.get_table_names())
        required = set(ALL_CONTROL_TABLES) | set(ALL_GATEWAY_TABLES)
        missing = sorted(required - names)
        version_tables = sorted(n for n in names if n.endswith("_alembic_version"))
        print(f"dialect={engine.dialect.name} missing={missing} version_tables={version_tables}")
        return 1 if missing else 0
    except Exception as exc:
        print(f"check failed: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

