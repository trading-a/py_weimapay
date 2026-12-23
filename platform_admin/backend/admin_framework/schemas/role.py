from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from admin_framework.schemas.common import UpdateModel


class RoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    code: str = Field(min_length=2, max_length=50)
    sort: int = 0
    status: int = Field(default=1, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class RoleUpdate(UpdateModel):
    _non_nullable_fields = {"name", "code", "sort", "status"}

    name: str | None = Field(default=None, max_length=50)
    code: str | None = Field(default=None, min_length=2, max_length=50)
    sort: int | None = None
    status: int | None = Field(default=None, ge=0, le=1)
    remark: str | None = Field(default=None, max_length=255)


class RoleMenuIn(BaseModel):
    menu_ids: list[int] = Field(default_factory=list, max_length=500)


class RoleOut(BaseModel):
    id: int
    name: str
    code: str
    sort: int = 0
    status: int = 1
    is_builtin: bool = False
    remark: str | None = None
    created_at: datetime | None = None
    user_count: int = 0
