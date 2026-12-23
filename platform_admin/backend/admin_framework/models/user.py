from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from admin_framework.db.base import (
    Base,
    IDType,
    SoftDeleteMixin,
    TimestampMixin,
    table_name,
    table_ref,
)
from admin_framework.models.associations import user_role


class User(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = table_name("user")

    id: Mapped[int] = mapped_column(IDType, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    password: Mapped[str] = mapped_column(String(100), nullable=False)
    nickname: Mapped[str] = mapped_column(String(50), nullable=False)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    gender: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avatar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1, index=True)
    is_superadmin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_login_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)

    roles = relationship("Role", secondary=user_role, back_populates="users", lazy="selectin")
