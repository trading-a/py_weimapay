from __future__ import annotations

from typing import Any, Sequence

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session


def paginate(db: Session, stmt: Select[Any], page: int, page_size: int) -> tuple[Sequence[Any], int]:
    if page < 1:
        raise ValueError("page 必须大于等于 1")
    if not 1 <= page_size <= 100:
        raise ValueError("page_size 必须在 1 到 100 之间")
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int(db.scalar(count_stmt) or 0)
    items = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).unique().all()
    return items, total
