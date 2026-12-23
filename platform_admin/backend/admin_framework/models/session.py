from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from admin_framework.db.base import Base, IDType, TimestampMixin, table_name, table_ref


class UserSession(TimestampMixin, Base):
    __tablename__ = table_name("user_session")

    id: Mapped[int] = mapped_column(IDType, primary_key=True, autoincrement=True)
    sid: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(
        IDType, ForeignKey(table_ref("user"), ondelete="CASCADE"), nullable=False, index=True
    )
    refresh_jti: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    login_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)

    user = relationship("User", lazy="joined")
