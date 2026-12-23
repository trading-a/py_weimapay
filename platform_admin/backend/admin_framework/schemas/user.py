from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from admin_framework.schemas.common import UpdateModel


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=50)
    password: str = Field(min_length=8, max_length=72)
    nickname: str = Field(min_length=1, max_length=50)
    email: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    gender: int = Field(default=0, ge=0, le=2)
    status: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)
    role_ids: list[int] = Field(default_factory=list, max_length=100)


class UserUpdate(UpdateModel):
    _non_nullable_fields = {"nickname", "gender", "status"}

    nickname: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    gender: int | None = Field(default=None, ge=0, le=2)
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class UserStatusIn(BaseModel):
    status: int = Field(ge=0, le=1)


class UserPasswordIn(BaseModel):
    password: str = Field(min_length=8, max_length=72)


class UserRoleIn(BaseModel):
    role_ids: list[int] = Field(default_factory=list, max_length=100)


class UserOut(BaseModel):
    id: int
    username: str
    nickname: str
    email: str | None = None
    phone: str | None = None
    gender: int = 0
    avatar: str | None = None
    status: int = 1
    is_superadmin: bool = False
    remark: str | None = None
    last_login_at: datetime | None = None
    last_login_ip: str | None = None
    created_at: datetime | None = None
    role_ids: list[int] = Field(default_factory=list)
    role_names: list[str] = Field(default_factory=list)
