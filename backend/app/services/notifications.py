from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.core.timeutil import now_utc
from app.models import AppPublication, NotificationAttempt, NotificationJob, Payment
from app.services.urls import assert_outbound_resolves_public

RESPONSE_BODY_LIMIT = 4096
_SENSITIVE_QUERY_KEYS = {"key", "secret", "token", "access_token", "signature"}
_SENSITIVE_HEADERS = {"cookie", "set-cookie", "authorization", "proxy-authorization"}


def redact_notification_url(url: str) -> str:
    """展示/落库前遮蔽旧版回调 URL 中的通信密钥，保留其余可核对参数。"""
    try:
        parts = urlsplit(url)
        pairs = parse_qsl(parts.query, keep_blank_values=True)
        safe = [
            (name, "REDACTED" if name.lower() in _SENSITIVE_QUERY_KEYS else value)
            for name, value in pairs
        ]
        return urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(safe, doseq=True), parts.fragment)
        )
    except Exception:
        return url.split("?", 1)[0]


def _safe_headers(headers) -> dict[str, str]:
    return {
        str(name): str(value)
        for name, value in headers.items()
        if str(name).lower() not in _SENSITIVE_HEADERS
    }


def claim_notification(db: Session) -> tuple[NotificationJob, str] | None:
    now = now_utc()
    due = or_(
        and_(
            NotificationJob.status.in_(["pending", "retrying"]),
            NotificationJob.next_attempt_at <= now,
        ),
        and_(
            NotificationJob.status == "delivering",
            NotificationJob.lease_until.is_not(None),
            NotificationJob.lease_until < now,
        ),
    )
    candidates = list(
        db.scalars(
            select(NotificationJob)
            .where(due)
            .order_by(NotificationJob.next_attempt_at, NotificationJob.id)
            .limit(get_settings().worker_batch_size)
        )
    )
    for job in candidates:
        token = secrets.token_urlsafe(20)
        condition = [NotificationJob.id == job.id]
        if job.status == "delivering":
            condition.append(NotificationJob.lease_token == job.lease_token)
        else:
            condition.append(NotificationJob.status.in_(["pending", "retrying"]))
            condition.append(NotificationJob.next_attempt_at <= now)
        result = db.execute(
            update(NotificationJob)
            .where(*condition)
            .values(
                status="delivering",
                lease_token=token,
                lease_until=now + timedelta(seconds=60),
                attempts=NotificationJob.attempts + 1,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 1:
            db.commit()
            db.refresh(job)
            return job, token
        db.rollback()
    return None


def _v2_headers(publication: AppPublication, event_id: str, body: str) -> dict[str, str]:
    snap = json.loads(publication.snapshot)
    secret = decrypt_secret(snap.get("v2_secret_enc"))
    timestamp = str(int(time.time()))
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    signing = f"v1\n{timestamp}\n{event_id}\n{digest}"
    signature = hmac.new(secret.encode("utf-8"), signing.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "User-Agent": "Weimapay-Webhook/1.0",
        "X-Webhook-Id": event_id,
        "X-Webhook-Timestamp": timestamp,
        "X-Webhook-Key-Id": publication.v2_key_id or "",
        "X-Webhook-Signature": signature,
    }


def _capture_response(outcome: dict, response: httpx.Response, ok: bool) -> None:
    text = response.text or ""
    outcome["response_status"] = response.status_code
    outcome["response_headers"] = _safe_headers(response.headers)
    outcome["response_body"] = text[:RESPONSE_BODY_LIMIT]
    outcome["response_body_truncated"] = len(text) > RESPONSE_BODY_LIMIT
    outcome["ok"] = ok
    if not ok and response.status_code == 200 and not outcome["error"]:
        outcome["error"] = "商户未返回 success"


def _attempt_delivery(db: Session, job: NotificationJob) -> dict:
    """执行一次投递，返回完整结果和已脱敏的请求/响应包。"""
    started_at = now_utc()
    started_perf = time.perf_counter()
    outcome: dict = {
        "ok": False,
        "http_status": None,
        "error": "",
        "request_method": "GET" if job.mode == "legacy" else "POST",
        "request_url": redact_notification_url(job.request_url),
        "request_headers": {},
        "request_body": job.request_body if job.mode != "legacy" else "",
        "response_headers": {},
        "response_body": "",
        "response_body_truncated": False,
    }
    try:
        assert_outbound_resolves_public(job.request_url)
        timeout = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            if job.mode == "legacy":
                headers = {"User-Agent": "Weimapay-Legacy/1.0"}
                outcome["request_headers"] = headers
                response = client.get(job.request_url, headers=headers)
                ok = 200 <= response.status_code < 300 and response.text.strip() == "success"
                outcome["error"] = "" if ok else "商户未返回 success"
                _capture_response(outcome, response, ok)
            else:
                publication = db.get(AppPublication, job.app_id)
                if publication is None:
                    outcome["error"] = "应用发布配置不存在"
                    return outcome
                headers = _v2_headers(publication, job.event_id, job.request_body)
                outcome["request_headers"] = headers
                response = client.post(
                    job.request_url, content=job.request_body.encode("utf-8"), headers=headers
                )
                ok = 200 <= response.status_code < 300
                outcome["error"] = "" if ok else f"HTTP {response.status_code}"
                _capture_response(outcome, response, ok)
    except Exception as exc:  # 网络/配置/解码异常都记录为一次失败尝试
        outcome["ok"] = False
        outcome["error"] = f"{type(exc).__name__}: {exc}"[:500]
    finally:
        finished_at = now_utc()
        outcome["http_status"] = outcome.get("response_status")
        outcome["started_at"] = started_at
        outcome["finished_at"] = finished_at
        outcome["duration_ms"] = max(0, int((time.perf_counter() - started_perf) * 1000))
    return outcome


def record_notification_attempt(
    db: Session, job: NotificationJob, outcome: dict
) -> NotificationAttempt:
    next_no = int(
        db.scalar(
            select(func.max(NotificationAttempt.attempt_no)).where(
                NotificationAttempt.job_id == job.id
            )
        )
        or 0
    ) + 1
    attempt = NotificationAttempt(
        job_id=job.id,
        event_id=job.event_id,
        attempt_no=next_no,
        started_at=outcome["started_at"],
        finished_at=outcome["finished_at"],
        duration_ms=outcome.get("duration_ms", 0),
        request_method=outcome.get("request_method", "POST"),
        request_url=outcome.get("request_url", "")[:800],
        request_headers=json.dumps(outcome.get("request_headers", {}), ensure_ascii=False),
        request_body=outcome.get("request_body", ""),
        response_status=outcome.get("http_status"),
        response_headers=json.dumps(
            outcome.get("response_headers", {}), ensure_ascii=False
        ),
        response_body=outcome.get("response_body", ""),
        response_body_truncated=bool(outcome.get("response_body_truncated")),
        success=bool(outcome.get("ok")),
        error_message=str(outcome.get("error", ""))[:500],
        created_at=outcome["finished_at"],
    )
    db.add(attempt)
    db.commit()
    return attempt


def finish_delivery(
    db: Session,
    job: NotificationJob,
    lease_token: str,
    *,
    ok: bool,
    http_status: int | None,
    error: str,
) -> None:
    now = now_utc()
    settings = get_settings()
    result = db.execute(
        update(NotificationJob)
        .where(
            NotificationJob.id == job.id,
            NotificationJob.status == "delivering",
            NotificationJob.lease_token == lease_token,
        )
        .values(
            last_http_status=http_status,
            last_error=(error or "")[:500],
            last_attempt_at=now,
            lease_token=None,
            lease_until=None,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        return
    db.refresh(job)
    if ok:
        job.status = "delivered"
        job.delivered_at = now
        if job.event_type == "payment.succeeded":
            payment = db.get(Payment, job.payment_id)
            if payment is not None and not payment.notify_acknowledged:
                payment.notify_acknowledged = True
                payment.version += 1
                payment.updated_at = now
    elif job.attempts >= settings.notification_max_attempts:
        job.status = "failed"
    else:
        job.status = "retrying"
        delay = min(3600 * 6, 30 * (2 ** max(0, job.attempts - 1)))
        job.next_attempt_at = now + timedelta(seconds=delay)
    db.commit()


def deliver_one(db: Session) -> bool:
    claimed = claim_notification(db)
    if claimed is None:
        return False
    job, token = claimed
    outcome = _attempt_delivery(db, job)
    record_notification_attempt(db, job, outcome)
    finish_delivery(
        db,
        job,
        token,
        ok=bool(outcome["ok"]),
        http_status=outcome.get("http_status"),
        error=str(outcome.get("error", "")),
    )
    return True


def run_worker_once(db: Session, limit: int = 100) -> int:
    processed = 0
    while processed < limit and deliver_one(db):
        processed += 1
    return processed


def resend_notification(db: Session, job: NotificationJob) -> NotificationJob:
    if job.status in {"pending", "retrying", "delivering"}:
        return job
    now = now_utc()
    job.status = "pending"
    job.attempts = 0
    job.next_attempt_at = now
    job.lease_token = None
    job.lease_until = None
    job.last_error = ""
    job.updated_at = now
    db.flush()
    return job
