from __future__ import annotations

from sqlalchemy import Column, ForeignKey, Table

from admin_framework.db.base import Base, IDType, table_name, table_ref

user_role = Table(
    table_name("user_role"),
    Base.metadata,
    Column("user_id", IDType, ForeignKey(table_ref("user"), ondelete="CASCADE"), primary_key=True),
    Column("role_id", IDType, ForeignKey(table_ref("role"), ondelete="CASCADE"), primary_key=True),
)

role_menu = Table(
    table_name("role_menu"),
    Base.metadata,
    Column("role_id", IDType, ForeignKey(table_ref("role"), ondelete="CASCADE"), primary_key=True),
    Column("menu_id", IDType, ForeignKey(table_ref("menu"), ondelete="CASCADE"), primary_key=True),
)
