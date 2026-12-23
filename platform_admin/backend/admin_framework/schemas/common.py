from __future__ import annotations

from typing import Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: int = 0
    message: str = "ok"
    data: T | None = None


class PageResult(BaseModel, Generic[T]):
    items: list[T] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 10


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UpdateModel(BaseModel):
    """Allow omitted fields while rejecting null for non-nullable columns."""

    _non_nullable_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="before")
    @classmethod
    def reject_explicit_null(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for field in cls._non_nullable_fields:
                if field in data and data[field] is None:
                    raise ValueError(f"字段 {field} 不能为 null")
        return data


class DeleteIdsIn(BaseModel):
    ids: list[int] | None = None
    all: bool = False


class OptionItem(BaseModel):
    id: int
    name: str
    code: str | None = None


class MessageOut(BaseModel):
    message: str


def as_dict(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(exclude_unset=True)
