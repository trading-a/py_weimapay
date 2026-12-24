from __future__ import annotations

import threading

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal, engine
from app.core.errors import AppError
from app.models import (
    AppPublication,
    MerchantApp,
    NotificationJob,
    Payment,
    Refund,
    User,
)
from app.services.auth import hash_password
from app.services.control import create_app, create_merchant, ensure_first_app
from app.services.payments import (
    confirm_payment,
    create_payment,
    create_refund,
    get_active_attempt,
    start_attempt,
)

pytestmark = pytest.mark.skipif(
    engine.dialect.name == "sqlite",
    reason="SQLite 只有一个写者；并发退款/确认由 MySQL/PostgreSQL 集成测试验证",
)


def _paid(data, order_no: str):
    db = SessionLocal()
    try:
        publication = db.get(AppPublication, data["app_id"])
        payment = create_payment(
            db,
            publication,
            merchant_order_no=order_no,
            amount=1000,
            currency="CNY",
            description="concurrency",
            api_mode="v2",
            channel="wechat_qr",
        )
        attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
        payment = confirm_payment(
            db,
            payment,
            provider_transaction_id="cc-tx-1",
            amount=1000,
            currency="CNY",
            attempt_public_id=attempt.public_id,
        )
        db.commit()
        return payment.id
    finally:
        db.close()


def test_concurrent_refunds_never_exceed_captured_amount(data):
    payment_id = _paid(data, "CONCURRENT-REFUND-1")
    barrier = threading.Barrier(2)
    results: list[tuple[str, str]] = []
    lock = threading.Lock()

    def worker():
        db = SessionLocal()
        try:
            payment = db.get(Payment, payment_id)
            barrier.wait(timeout=10)
            refund = create_refund(db, payment, amount=600, reason="race")
            db.commit()
            value = ("ok", refund.status)
        except AppError as exc:
            db.rollback()
            value = ("error", exc.code)
        except Exception as exc:  # pragma: no cover - 错误信息用于定位数据库并发问题
            db.rollback()
            value = ("unexpected", type(exc).__name__)
        finally:
            db.close()
        with lock:
            results.append(value)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert sorted(results) == [("error", "REFUND_EXCEEDS_AVAILABLE"), ("ok", "succeeded")]
    db = SessionLocal()
    try:
        payment = db.get(Payment, payment_id)
        assert payment.refunded_amount == 600
        assert db.scalar(select(func.count(Refund.id))) == 1
    finally:
        db.close()


def test_concurrent_confirmation_writes_one_outbox_event(data):
    db = SessionLocal()
    try:
        publication = db.get(AppPublication, data["app_id"])
        payment = create_payment(
            db,
            publication,
            merchant_order_no="CONCURRENT-CONFIRM-1",
            amount=1000,
            currency="CNY",
            description="confirm race",
            api_mode="v2",
            channel="wechat_qr",
            notify_url="http://merchant.test/notify",
        )
        attempt = start_attempt(db, payment, publication, channel_code="wechat_qr")
        db.commit()
        payment_id = payment.id
        attempt_id = attempt.public_id
    finally:
        db.close()

    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def worker():
        session = SessionLocal()
        try:
            loaded = session.get(Payment, payment_id)
            barrier.wait(timeout=10)
            result = confirm_payment(
                session,
                loaded,
                provider_transaction_id="cc-provider-1",
                amount=1000,
                currency="CNY",
                attempt_public_id=attempt_id,
            )
            session.commit()
            value = result.status
        except AppError as exc:
            session.rollback()
            value = exc.code
        except Exception as exc:  # pragma: no cover
            session.rollback()
            value = type(exc).__name__
        finally:
            session.close()
        with lock:
            results.append(value)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert "succeeded" in results
    assert all(value in {"succeeded", "PAYMENT_STATE_CONFLICT"} for value in results)

    verify = SessionLocal()
    try:
        payment = verify.get(Payment, payment_id)
        assert payment.status == "succeeded"
        assert payment.notify_acknowledged is False
        assert verify.scalar(
            select(func.count(NotificationJob.id)).where(NotificationJob.payment_id == payment_id)
        ) == 1
        attempt = get_active_attempt(verify, payment)
        assert attempt is not None and attempt.status == "succeeded"
    finally:
        verify.close()


def _new_merchant() -> int:
    db = SessionLocal()
    try:
        owner = User(
            email=f"concurrent-{threading.get_ident()}-{id(db)}@test.local",
            password_hash=hash_password("Owner@123456"),
            display_name="并发默认应用",
            status="active",
        )
        db.add(owner)
        db.flush()
        merchant, _ = create_merchant(
            db, name="并发默认应用商户", owner_user_id=owner.id
        )
        db.commit()
        return merchant.id
    finally:
        db.close()


def test_concurrent_approval_creates_exactly_one_default_app(data):
    merchant_id = _new_merchant()
    barrier = threading.Barrier(2)
    created_flags: list[bool] = []
    failures: list[str] = []
    lock = threading.Lock()

    def worker():
        db = SessionLocal()
        try:
            barrier.wait(timeout=10)
            _app, created = ensure_first_app(db, merchant_id)
            db.commit()
            with lock:
                created_flags.append(created)
        except Exception as exc:  # pragma: no cover - 定位数据库并发问题
            db.rollback()
            with lock:
                failures.append(type(exc).__name__)
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert failures == []
    assert sorted(created_flags) == [False, True]
    with SessionLocal() as db:
        apps = list(
            db.scalars(
                select(MerchantApp).where(MerchantApp.merchant_id == merchant_id)
            )
        )
        assert len(apps) == 1
        assert apps[0].name == "默认收款应用"


def test_concurrent_first_app_creation_never_auto_creates_twice(data):
    merchant_id = _new_merchant()
    barrier = threading.Barrier(2)
    auto_created: list[bool] = []
    failures: list[str] = []
    lock = threading.Lock()

    def auto_worker():
        db = SessionLocal()
        try:
            barrier.wait(timeout=10)
            _app, created = ensure_first_app(db, merchant_id)
            db.commit()
            with lock:
                auto_created.append(created)
        except Exception as exc:  # pragma: no cover
            db.rollback()
            with lock:
                failures.append(f"auto:{type(exc).__name__}:{exc}")
        finally:
            db.close()

    def manual_worker():
        db = SessionLocal()
        try:
            barrier.wait(timeout=10)
            create_app(
                db,
                merchant_id,
                {"name": "商户手工创建", "allowed_channels": ["wechat_qr"]},
            )
            db.commit()
        except Exception as exc:  # pragma: no cover
            db.rollback()
            with lock:
                failures.append(f"manual:{type(exc).__name__}:{exc}")
        finally:
            db.close()

    threads = [
        threading.Thread(target=auto_worker),
        threading.Thread(target=manual_worker),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert failures == []
    assert len(auto_created) == 1
    assert auto_created[0] in {True, False}
    with SessionLocal() as db:
        apps = list(
            db.scalars(
                select(MerchantApp).where(MerchantApp.merchant_id == merchant_id)
            )
        )
        names = {app.name for app in apps}
        assert "商户手工创建" in names
        if auto_created[0]:
            assert names == {"默认收款应用", "商户手工创建"}
            assert len(apps) == 2
        else:
            assert names == {"商户手工创建"}
            assert len(apps) == 1
