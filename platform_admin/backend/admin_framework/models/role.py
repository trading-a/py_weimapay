from __future__ import annotations

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from admin_framework.db.base import Base, IDType, SoftDeleteMixin, TimestampMixin, table_name
from admin_framework.models.associations import role_menu, user_role


class Role(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = table_name("role")

    id: Mapped[int] = mapped_column(IDType, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1, index=True)
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True)

    users = relationship("User", secondary=user_role, back_populates="roles")
    menus = relationship("Menu", secondary=role_menu, back_populates="roles", lazy="selectin")
