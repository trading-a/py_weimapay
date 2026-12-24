from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import bad_request, not_found
from app.models import MerchantApp


@dataclass(frozen=True)
class NumericAppFilter:
    """Compatibility filter for an old numeric app_id that no longer resolves."""

    id: int


def resolve_app_scope(
    db: Session,
    app_public_id: str | None,
    *,
    merchant_id: int | None = None,
) -> MerchantApp | None:
    """Resolve the optional public app filter inside the caller's merchant scope."""
    public_id = (app_public_id or "").strip()
    if not public_id:
        return None
    app = db.scalar(select(MerchantApp).where(MerchantApp.public_id == public_id))
    if app is None or (merchant_id is not None and app.merchant_id != merchant_id):
        raise not_found("应用不存在")
    return app


def resolve_app_filter(
    db: Session,
    app_public_id: str | None,
    numeric_app_id: int | None,
    *,
    merchant_id: int | None = None,
) -> MerchantApp | NumericAppFilter | None:
    """Resolve the canonical filter while keeping numeric app_id support."""
    app = resolve_app_scope(db, app_public_id, merchant_id=merchant_id)
    if numeric_app_id is None:
        return app
    fallback = db.get(MerchantApp, numeric_app_id)
    if fallback is None or (merchant_id is not None and fallback.merchant_id != merchant_id):
        if app is not None:
            raise not_found("应用不存在")
        return NumericAppFilter(numeric_app_id)
    if app is not None and app.id != fallback.id:
        raise bad_request("应用筛选参数不一致")
    return fallback
