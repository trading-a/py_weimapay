from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def now_utc() -> datetime:
    # 全系统统一秒精度：MySQL 的 DATETIME 默认会四舍五入小数秒，可能把“立即执行”
    # 的任务推到下一秒；统一截断后，三种数据库上的时间语义一致。
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def local_day(value: datetime) -> str:
    tz = ZoneInfo(get_settings().timezone)
    return value.replace(tzinfo=timezone.utc).astimezone(tz).strftime("%Y-%m-%d")


def local_day_start_utc(day: str) -> datetime:
    tz = ZoneInfo(get_settings().timezone)
    local = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=tz)
    return local.astimezone(timezone.utc).replace(tzinfo=None)
