from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from admin_framework.core.config import get_settings

# SQLite only auto-increments INTEGER primary keys; MySQL/PostgreSQL use BIGINT.
IDType = BigInteger().with_variant(Integer, "sqlite")

# 统一表前缀在进程启动时确定；修改配置后需重启进程并重建数据库。
TABLE_PREFIX = get_settings().database.table_prefix


def table_name(logical_name: str) -> str:
    """把逻辑表名转换为带统一前缀的实际表名。"""
    return f"{TABLE_PREFIX}{logical_name}"


def table_ref(logical_table: str, column: str = "id") -> str:
    """生成 ForeignKey 使用的 '实际表名.列名'。"""
    return f"{table_name(logical_table)}.{column}"


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, nullable=False
    )


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
