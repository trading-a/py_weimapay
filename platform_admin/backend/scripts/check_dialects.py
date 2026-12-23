from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_mock_engine, select
from sqlalchemy.schema import CreateTable

import admin_framework.models  # noqa: F401
from admin_framework.db.base import Base
from admin_framework.models.log import LoginLog, OperationLog
from admin_framework.models.user import User

DIALECT_URLS = [
    "sqlite://",
    "mysql+pymysql://user:pass@127.0.0.1:3306/placeholder",
    "postgresql+psycopg://user:pass@127.0.0.1:5432/placeholder",
]


def main() -> None:
    statements = [
        select(User).where(User.deleted_at.is_(None), User.username.ilike("%admin%")),
        select(LoginLog.id).where(LoginLog.status == 1),
        select(OperationLog.id).where(OperationLog.created_at.is_not(None)),
    ]
    for url in DIALECT_URLS:
        engine = create_mock_engine(url, lambda *args, **kwargs: None)
        dialect = engine.dialect
        for table in Base.metadata.sorted_tables:
            str(CreateTable(table).compile(dialect=dialect))
        for statement in statements:
            str(statement.compile(dialect=dialect))
        print(f"[dialect] {dialect.name}: {len(Base.metadata.tables)} tables + queries OK")


if __name__ == "__main__":
    main()
