from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from admin_framework.core.deps import AuthContext, require_perm
from admin_framework.core.response import page_data, success
from admin_framework.utils.operation_log import operation_log

from app.models import SystemConfig
from app.services import system_configs as config_service
from business_api.router import _audit, get_business_db

router = APIRouter(prefix="/system-configs", tags=["系统参数"])

_FIELD_LABELS = {
    "name": "名称",
    "config_group": "分组",
    "remark": "备注",
}


def _change_detail(
    config: SystemConfig, changes: dict[str, tuple[Any, Any]]
) -> str:
    parts: list[str] = []
    for field, (old, new) in changes.items():
        if field == "config_value":
            if config.value_type == "bool":
                parts.append(f"参数值 {old} → {new}")
            else:
                parts.append("参数值已修改")
        elif field == "config_key":
            parts.append(f"参数键 {old} → {new}")
        elif field == "value_type":
            parts.append(f"值类型 {old} → {new}")
        else:
            parts.append(f"{_FIELD_LABELS.get(field, field)}已修改")
    return f"{config.name}（{config.config_key}）：" + "；".join(parts)


@router.get("", summary="系统参数列表")
def list_system_configs(
    keyword: str | None = None,
    config_group: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("system:config:list")),
):
    items, total = config_service.list_configs(
        db, page, page_size, keyword, config_group
    )
    return success(page_data(items, total, page, page_size))


@router.get("/{config_id}", summary="系统参数详情")
def get_system_config(
    config_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("system:config:list")),
):
    config = config_service.get_config_or_404(db, config_id)
    return success(config_service.serialize_config(config))


@router.post("", summary="新增系统参数")
@operation_log(module="参数设置", action="新增参数", perm_code="system:config:add")
def create_system_config(
    request: Request,
    payload: dict[str, Any],
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("system:config:add")),
):
    config = config_service.create_config(db, payload)
    _audit(
        db,
        auth,
        "system_config.create",
        target_type="system_config",
        target_id=str(config.id),
        detail=f"{config.name}（{config.config_key}）",
        request=request,
    )
    db.commit()
    db.refresh(config)
    return success(config_service.serialize_config(config), "新增成功")


@router.put("/{config_id}", summary="修改系统参数")
@operation_log(module="参数设置", action="修改参数", perm_code="system:config:edit")
def update_system_config(
    request: Request,
    config_id: int,
    payload: dict[str, Any],
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("system:config:edit")),
):
    config, changes = config_service.update_config(db, config_id, payload)
    if changes:
        _audit(
            db,
            auth,
            "system_config.update",
            target_type="system_config",
            target_id=str(config.id),
            detail=_change_detail(config, changes),
            request=request,
        )
    db.commit()
    db.refresh(config)
    return success(config_service.serialize_config(config), "修改成功")


@router.delete("/{config_id}", summary="删除系统参数")
@operation_log(module="参数设置", action="删除参数", perm_code="system:config:delete")
def delete_system_config(
    request: Request,
    config_id: int,
    db: Session = Depends(get_business_db),
    auth: AuthContext = Depends(require_perm("system:config:delete")),
):
    config = config_service.get_config_or_404(db, config_id)
    detail = f"{config.name}（{config.config_key}）"
    config_service.delete_config(db, config_id)
    _audit(
        db,
        auth,
        "system_config.delete",
        target_type="system_config",
        target_id=str(config_id),
        detail=detail,
        request=request,
    )
    db.commit()
    return success(None, "删除成功")
