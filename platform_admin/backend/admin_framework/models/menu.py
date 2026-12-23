from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from admin_framework.db.base import (
    Base,
    IDType,
    SoftDeleteMixin,
    TimestampMixin,
    table_name,
    table_ref,
)
from admin_framework.models.associations import role_menu


class Menu(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = table_name("menu")

    id: Mapped[int] = mapped_column(IDType, primary_key=True, autoincrement=True)
    parent_id: Mapped[int | None] = mapped_column(
        IDType, ForeignKey(table_ref("menu"), ondelete="RESTRICT"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    type: Mapped[str] = mapped_column(String(1), nullable=False)  # M / C / F
    path: Mapped[str | None] = mapped_column(String(200), nullable=True)
    component: Mapped[str | None] = mapped_column(String(200), nullable=True)
    redirect: Mapped[str | None] = mapped_column(String(200), nullable=True)
    icon: Mapped[str | None] = mapped_column(String(100), nullable=True)
    permission: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1, index=True)
    keep_alive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    roles = relationship("Role", secondary=role_menu, back_populates="menus")
