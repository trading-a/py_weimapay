from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from admin_framework.schemas.common import UpdateModel


class MenuCreate(BaseModel):
    parent_id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=50)
    type: Literal["M", "C", "F"] = "C"
    path: str | None = Field(default=None, max_length=200)
    component: str | None = Field(default=None, max_length=200)
    redirect: str | None = Field(default=None, max_length=200)
    icon: str | None = Field(default=None, max_length=100)
    permission: str | None = Field(default=None, max_length=100)
    sort: int = 0
    visible: bool = True
    status: int = Field(default=1, ge=0, le=1)
    keep_alive: bool = True

    @model_validator(mode="after")
    def validate_route_fields(self):
        if self.type == "C" and (not (self.path or "").strip() or not (self.component or "").strip()):
            raise ValueError("菜单类型必须填写路由路径和前端组件")
        if self.type == "F" and not (self.permission or "").strip():
            raise ValueError("按钮类型必须填写权限编码")
        return self


class MenuUpdate(UpdateModel):
    _non_nullable_fields = {"name", "type", "sort", "visible", "status", "keep_alive"}

    parent_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, max_length=50)
    type: Literal["M", "C", "F"] | None = None
    path: str | None = Field(default=None, max_length=200)
    component: str | None = Field(default=None, max_length=200)
    redirect: str | None = Field(default=None, max_length=200)
    icon: str | None = Field(default=None, max_length=100)
    permission: str | None = Field(default=None, max_length=100)
    sort: int | None = None
    visible: bool | None = None
    status: int | None = Field(default=None, ge=0, le=1)
    keep_alive: bool | None = None


class MenuOut(BaseModel):
    id: int
    parent_id: int | None = None
    name: str
    type: str
    path: str | None = None
    component: str | None = None
    redirect: str | None = None
    icon: str | None = None
    permission: str | None = None
    sort: int = 0
    visible: bool = True
    status: int = 1
    keep_alive: bool = True
    children: list["MenuOut"] | None = None


class RouteOut(BaseModel):
    id: int
    parent_id: int | None = None
    name: str
    path: str | None = None
    component: str | None = None
    redirect: str | None = None
    icon: str | None = None
    visible: bool = True
    keep_alive: bool = True
    sort: int = 0
    children: list["RouteOut"] | None = None


MenuOut.model_rebuild()
RouteOut.model_rebuild()
