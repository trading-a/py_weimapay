from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import local_day, local_day_start_utc, now_utc
from app.models import ChannelAccount, Merchant, MerchantApp, Payment, QrCode, Refund


def _scope_condition(query, merchant_id: int | None):  # noqa: ANN001
    if merchant_id is not None:
        return query.where(Payment.merchant_id == merchant_id)
    return query.where(Payment.business_type == "payment")


def overview(
    db: Session,
    merchant_id: int | None,
    days: int = 14,
    app_id: int | None = None,
) -> dict:
    days = max(1, min(days, 90))
    now = now_utc()
    today_local = local_day(now)
    today = datetime.strptime(today_local, "%Y-%m-%d")
    start = local_day_start_utc((today - timedelta(days=days - 1)).strftime("%Y-%m-%d"))
    day_keys = [
        (today - timedelta(days=offset)).strftime("%Y-%m-%d")
        for offset in range(days - 1, -1, -1)
    ]
    daily = {
        key: {"date": key, "paid_amount": 0, "paid_count": 0, "refund_amount": 0, "refund_count": 0}
        for key in day_keys
    }
    payment_query = select(Payment).where(Payment.paid_at.is_not(None), Payment.paid_at >= start)
    payment_query = _scope_condition(payment_query, merchant_id)
    if app_id is not None:
        payment_query = payment_query.where(Payment.app_id == app_id)
    payments = list(
        db.scalars(payment_query.where(Payment.status == "succeeded").order_by(Payment.paid_at))
    )
    paid_amount = 0
    commission_amount = 0
    paid_count = 0
    for payment in payments:
        paid_amount += payment.amount
        paid_count += 1
        commission_amount += payment.commission_amount or 0
        key = local_day(payment.paid_at)
        if key in daily:
            daily[key]["paid_amount"] += payment.amount
            daily[key]["paid_count"] += 1
    refunds = list(
        db.scalars(
            select(Refund)
            .join(Payment, Payment.id == Refund.payment_id)
            .where(
                Refund.status == "succeeded",
                Refund.completed_at.is_not(None),
                Refund.completed_at >= start,
                *([] if merchant_id is not None else [Payment.business_type == "payment"]),
                *([] if merchant_id is None else [Payment.merchant_id == merchant_id]),
                *([] if app_id is None else [Refund.app_id == app_id]),
            )
            .order_by(Refund.completed_at)
        )
    )
    refund_amount = sum(refund.amount for refund in refunds)
    for refund in refunds:
        key = local_day(refund.completed_at)
        if key in daily:
            daily[key]["refund_amount"] += refund.amount
            daily[key]["refund_count"] += 1
    created_query = select(func.count(Payment.id)).where(
        Payment.created_at >= start,
        *([] if merchant_id is not None else [Payment.business_type == "payment"]),
    )
    if merchant_id is not None:
        created_query = created_query.where(Payment.merchant_id == merchant_id)
    if app_id is not None:
        created_query = created_query.where(Payment.app_id == app_id)
    created_count = int(db.scalar(created_query) or 0)
    recent_query = (
        select(Payment)
        .where(*([] if merchant_id is not None else [Payment.business_type == "payment"]))
        .order_by(Payment.created_at.desc())
        .limit(6)
    )
    if merchant_id is not None:
        recent_query = recent_query.where(Payment.merchant_id == merchant_id)
    if app_id is not None:
        recent_query = recent_query.where(Payment.app_id == app_id)
    recent = list(db.scalars(recent_query))
    return {
        "range": {"days": days, "from": day_keys[0], "to": day_keys[-1], "timezone": get_settings().timezone},
        "totals": {
            "paid_amount": paid_amount,
            "paid_count": paid_count,
            "refund_amount": refund_amount,
            "refund_count": len(refunds),
            "net_amount": paid_amount - refund_amount,
            "commission_amount": commission_amount,
            "created_count": created_count,
        },
        "daily": list(daily.values()),
        "recent_payments": recent,
    }


def merchant_counts(db: Session) -> dict:
    rows = db.execute(
        select(Payment.merchant_id, func.count(Payment.id)).group_by(Payment.merchant_id)
    ).all()
    return {int(merchant_id): int(count) for merchant_id, count in rows}


def statistics(
    db: Session,
    merchant_id: int | None,
    days: int = 30,
    channel: str | None = None,
    app_id: int | None = None,
) -> dict:
    """按成功收款/退款发生时间统计，同时给出期间创建单的当前状态分布。"""
    days = max(1, min(days, 90))
    now = now_utc()
    tz = get_settings().timezone
    today = datetime.strptime(local_day(now), "%Y-%m-%d")
    day_keys = [
        (today - timedelta(days=offset)).strftime("%Y-%m-%d")
        for offset in range(days - 1, -1, -1)
    ]
    start = local_day_start_utc(day_keys[0])
    day_index = {key: index for index, key in enumerate(day_keys)}
    daily = {
        key: {
            "date": key,
            "paid_amount": 0,
            "paid_count": 0,
            "refund_amount": 0,
            "refund_count": 0,
            "commission_amount": 0,
        }
        for key in day_keys
    }

    created_rows = list(
        db.scalars(
            select(Payment).where(
                Payment.created_at >= start,
                *([] if merchant_id is not None else [Payment.business_type == "payment"]),
                *([] if merchant_id is None else [Payment.merchant_id == merchant_id]),
                *([] if not channel else [Payment.channel == channel]),
                *([] if app_id is None else [Payment.app_id == app_id]),
            )
        )
    )
    status_map: dict[str, dict] = {}
    for payment in created_rows:
        bucket = status_map.setdefault(payment.status, {"status": payment.status, "count": 0, "amount": 0})
        bucket["count"] += 1
        bucket["amount"] += payment.amount

    paid_rows = list(
        db.scalars(
            select(Payment).where(
                Payment.paid_at.is_not(None),
                Payment.paid_at >= start,
                Payment.status == "succeeded",
                *([] if merchant_id is not None else [Payment.business_type == "payment"]),
                *([] if merchant_id is None else [Payment.merchant_id == merchant_id]),
                *([] if not channel else [Payment.channel == channel]),
                *([] if app_id is None else [Payment.app_id == app_id]),
            )
        )
    )
    channel_map: dict[str, dict] = {}
    app_map: dict[str, dict] = {}
    merchant_map: dict[int, dict] = {}
    qr_map: dict[str, dict] = {}
    qr_other = {
        "paid_amount": 0,
        "paid_count": 0,
        "refund_amount": 0,
        "refund_count": 0,
        "commission_amount": 0,
    }
    paid_total = 0
    fee_total = 0

    def qr_bucket(qrcode_public_id: str) -> dict:
        return qr_map.setdefault(
            qrcode_public_id,
            {
                "qrcode_public_id": qrcode_public_id,
                "qrcode_name": "",
                "channel": "",
                "qrcode_status": "deleted",
                "paid_amount": 0,
                "paid_count": 0,
                "refund_amount": 0,
                "refund_count": 0,
                "commission_amount": 0,
                "_trend": [0] * len(day_keys),
                "_latest_key": None,
                "_latest_snapshot_name": "",
            },
        )

    def remember_snapshot(bucket: dict, payment: Payment) -> None:
        key = (
            payment.paid_at or payment.created_at or datetime.min,
            payment.id or 0,
        )
        if bucket["_latest_key"] is None or key >= bucket["_latest_key"]:
            bucket["_latest_key"] = key
            bucket["_latest_snapshot_name"] = payment.qrcode_name or ""

    for payment in paid_rows:
        paid_total += payment.amount
        fee_total += payment.commission_amount or 0
        key = local_day(payment.paid_at)
        if key in daily:
            daily[key]["paid_amount"] += payment.amount
            daily[key]["paid_count"] += 1
            daily[key]["commission_amount"] += payment.commission_amount or 0
        channel_key = payment.channel or "unknown"
        bucket = channel_map.setdefault(
            channel_key, {"channel": channel_key, "paid_amount": 0, "paid_count": 0}
        )
        bucket["paid_amount"] += payment.amount
        bucket["paid_count"] += 1
        app_bucket = app_map.setdefault(
            payment.app_public_id,
            {
                "app_public_id": payment.app_public_id,
                "app_name": payment.app_public_id,
                "paid_amount": 0,
                "paid_count": 0,
            },
        )
        app_bucket["paid_amount"] += payment.amount
        app_bucket["paid_count"] += 1
        merchant_bucket = merchant_map.setdefault(
            payment.merchant_id,
            {
                "merchant_id": payment.merchant_id,
                "merchant_name": "",
                "paid_amount": 0,
                "paid_count": 0,
                "refund_amount": 0,
            },
        )
        merchant_bucket["paid_amount"] += payment.amount
        merchant_bucket["paid_count"] += 1
        qr_id = payment.qrcode_public_id or ""
        if qr_id:
            qr = qr_bucket(qr_id)
            qr["paid_amount"] += payment.amount
            qr["paid_count"] += 1
            qr["commission_amount"] += payment.commission_amount or 0
            qr["channel"] = payment.channel or qr["channel"]
            remember_snapshot(qr, payment)
            if key in day_index:
                qr["_trend"][day_index[key]] += payment.amount
        else:
            qr_other["paid_amount"] += payment.amount
            qr_other["paid_count"] += 1
            qr_other["commission_amount"] += payment.commission_amount or 0

    refund_rows = list(
        db.execute(
            select(Refund, Payment)
            .join(Payment, Payment.id == Refund.payment_id)
            .where(
                Refund.status == "succeeded",
                Refund.completed_at.is_not(None),
                Refund.completed_at >= start,
                *([] if merchant_id is not None else [Payment.business_type == "payment"]),
                *([] if merchant_id is None else [Payment.merchant_id == merchant_id]),
                *([] if not channel else [Payment.channel == channel]),
                *([] if app_id is None else [Refund.app_id == app_id]),
            )
        ).all()
    )
    refund_total = 0
    for refund, payment in refund_rows:
        refund_total += refund.amount
        key = local_day(refund.completed_at)
        if key in daily:
            daily[key]["refund_amount"] += refund.amount
            daily[key]["refund_count"] += 1
        bucket = merchant_map.setdefault(
            payment.merchant_id,
            {
                "merchant_id": payment.merchant_id,
                "merchant_name": "",
                "paid_amount": 0,
                "paid_count": 0,
                "refund_amount": 0,
            },
        )
        bucket["refund_amount"] += refund.amount
        qr_id = payment.qrcode_public_id or ""
        if qr_id:
            qr = qr_bucket(qr_id)
            qr["refund_amount"] += refund.amount
            qr["refund_count"] += 1
            qr["channel"] = payment.channel or qr["channel"]
            remember_snapshot(qr, payment)
        else:
            qr_other["refund_amount"] += refund.amount
            qr_other["refund_count"] += 1

    channel_labels = {
        row.code: row.display_name for row in db.scalars(select(ChannelAccount))
    }
    channels = []
    for bucket in sorted(channel_map.values(), key=lambda item: item["paid_amount"], reverse=True):
        display_name = channel_labels.get(bucket["channel"])
        if display_name is None:
            display_name = "未知渠道" if bucket["channel"] == "unknown" else bucket["channel"]
        channels.append(
            {
                **bucket,
                "display_name": display_name,
                "share_bps": int(bucket["paid_amount"] * 10000 / paid_total) if paid_total else 0,
            }
        )
    app_names = {
        row.public_id: row.name for row in db.scalars(select(MerchantApp))
    }
    apps = []
    for bucket in sorted(app_map.values(), key=lambda item: item["paid_amount"], reverse=True):
        bucket["app_name"] = app_names.get(bucket["app_public_id"], bucket["app_public_id"])
        apps.append(bucket)
    merchant_names = {
        row.id: row.name for row in db.scalars(select(Merchant))
    }
    merchants = []
    for bucket in sorted(merchant_map.values(), key=lambda item: item["paid_amount"], reverse=True):
        bucket["merchant_name"] = merchant_names.get(bucket["merchant_id"], "未知商户")
        merchants.append(bucket)

    qr_assets = {
        row.public_id: row
        for row in db.scalars(
            select(QrCode).where(
                QrCode.public_id.in_(list(qr_map.keys())),
                *([] if merchant_id is None else [QrCode.merchant_id == merchant_id]),
            )
        )
    }
    qrcodes = []
    for bucket in qr_map.values():
        asset = qr_assets.get(bucket["qrcode_public_id"])
        if asset is not None:
            bucket["qrcode_name"] = asset.name
            bucket["qrcode_status"] = asset.status
            bucket["channel"] = asset.channel or bucket["channel"]
        else:
            bucket["qrcode_name"] = bucket["_latest_snapshot_name"] or "已删除二维码"
            bucket["qrcode_status"] = "deleted"
        trend = bucket.pop("_trend")
        bucket.pop("_latest_key", None)
        bucket.pop("_latest_snapshot_name", None)
        bucket["net_amount"] = bucket["paid_amount"] - bucket["refund_amount"]
        bucket["average_ticket"] = (
            bucket["paid_amount"] // bucket["paid_count"] if bucket["paid_count"] else 0
        )
        bucket["share_bps"] = (
            int(bucket["paid_amount"] * 10000 / paid_total) if paid_total else 0
        )
        bucket["trend"] = trend
        qrcodes.append(bucket)
    qrcodes.sort(
        key=lambda item: (
            -item["paid_amount"],
            -item["paid_count"],
            -item["refund_amount"],
            item["qrcode_name"],
        )
    )
    qr_other.update(
        {
            "qrcode_public_id": "",
            "qrcode_name": "其他/未关联二维码",
            "net_amount": qr_other["paid_amount"] - qr_other["refund_amount"],
            "average_ticket": (
                qr_other["paid_amount"] // qr_other["paid_count"]
                if qr_other["paid_count"]
                else 0
            ),
            "share_bps": (
                int(qr_other["paid_amount"] * 10000 / paid_total) if paid_total else 0
            ),
        }
    )

    idle_qrcodes: list[dict] = []
    idle_qrcode_count = 0
    if merchant_id is not None:
        idle_stmt = select(QrCode).where(
            QrCode.merchant_id == merchant_id,
            QrCode.status == "active",
        )
        if app_id is not None:
            idle_stmt = idle_stmt.where(QrCode.app_id == app_id)
        if channel:
            idle_stmt = idle_stmt.where(QrCode.channel == channel)
        idle_rows = [
            qr
            for qr in db.scalars(idle_stmt.order_by(QrCode.id))
            if qr.public_id not in qr_map
        ]
        idle_qrcode_count = len(idle_rows)
        idle_qrcodes = [
            {
                "qrcode_public_id": qr.public_id,
                "name": qr.name,
                "channel": qr.channel,
            }
            for qr in idle_rows[:100]
        ]

    paid_count = len(paid_rows)
    return {
        "range": {
            "days": days,
            "from": day_keys[0],
            "to": day_keys[-1],
            "timezone": tz,
            "channel": channel or "",
            "merchant_id": merchant_id,
            "app_id": app_id,
        },
        "totals": {
            "paid_amount": paid_total,
            "paid_count": paid_count,
            "refund_amount": refund_total,
            "refund_count": len(refund_rows),
            "net_amount": paid_total - refund_total,
            "commission_amount": fee_total,
            "average_ticket": paid_total // paid_count if paid_count else 0,
            "created_count": len(created_rows),
        },
        "daily": list(daily.values()),
        "channels": channels,
        "status_breakdown": sorted(status_map.values(), key=lambda item: item["count"], reverse=True),
        "apps": apps[:12],
        "merchants": merchants[:20] if merchant_id is None else merchants,
        "qrcodes": qrcodes,
        "qrcode_other": qr_other,
        "idle_qrcodes": idle_qrcodes,
        "idle_qrcode_count": idle_qrcode_count,
    }
