from __future__ import annotations

from pydantic import BaseModel, Field

from admin_framework.schemas.common import UpdateModel


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=72)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=10)


class UserBrief(BaseModel):
    id: int
    username: str
    nickname: str
    is_superadmin: bool = False


class RoleBrief(BaseModel):
    id: int
    name: str
    code: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int
    user: UserBrief | None = None


class MeOut(BaseModel):
    id: int
    username: str
    nickname: str
    email: str | None = None
    phone: str | None = None
    gender: int = 0
    avatar: str | None = None
    is_superadmin: bool = False
    roles: list[RoleBrief] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)


class ChangePasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


class ProfileUpdateIn(UpdateModel):
    _non_nullable_fields = {"nickname", "gender"}

    nickname: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)
    gender: int | None = Field(default=None, ge=0, le=2)
    avatar: str | None = Field(default=None, max_length=255)
