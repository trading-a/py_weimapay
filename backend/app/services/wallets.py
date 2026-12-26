from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.crypto import new_token
from app.core.errors import bad_request, conflict
from app.core.timeutil import iso_utc, now_utc
from app.models import Merchant, MerchantWallet, Payment, WalletLedger
from app.services.system_configs import initial_gift_amount_cents

BILL_RECHARGE = "recharge"
BILL_ADMIN_RECHARGE = "admin_recharge"
BILL_ADMIN_GIFT = "admin_gift"
BILL_SYSTEM_GIFT = "system_gift"

BILL_LABELS = {
    BILL_RECHARGE: "在线充值",
    BILL_ADMIN_RECHARGE: "管理员充值",
    BILL_ADMIN_GIFT: "管理员赠送",
    BILL_SYSTEM_GIFT: "系统赠送",
}


def wallet_for(db: Session, merchant_id: int) -> MerchantWallet | None:
    return db.scalar(
        select(MerchantWallet).where(MerchantWallet.merchant_id == merchant_id)
    )


def wallet_balance(db: Session, merchant_id: int) -> int:
    balance = db.scalar(
        select(MerchantWallet.balance).where(MerchantWallet.merchant_id == merchant_id)
    )
    return int(balance or 0)


def _ensure_wallet(db: Session, merchant_id: int) -> MerchantWallet:
    wallet = wallet_for(db, merchant_id)
    if wallet is not None:
        return wallet
    now = now_utc()
    wallet = MerchantWallet(
        merchant_id=merchant_id,
        balance=0,
        version=0,
        created_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(wallet)
            db.flush()
        return wallet
    except IntegrityError:
        existing = wallet_for(db, merchant_id)
        if existing is None:
            raise
        return existing


def _credit(
    db: Session,
    *,
    merchant_id: int,
    amount: int,
    bill_type: str,
    idempotency_key: str,
    payment: Payment | None = None,
    reference_no: str = "",
    evidence_no: str = "",
    operator_admin_id: int | None = None,
    operator_name: str = "",
    reason: str = "",
) -> WalletLedger:
    if amount <= 0:
        raise bad_request("入账金额必须大于零")
    existing = db.scalar(
        select(WalletLedger).where(WalletLedger.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing
    wallet = _ensure_wallet(db, merchant_id)
    db.refresh(wallet)
    new_balance = int(wallet.balance) + amount
    now = now_utc()
    try:
        with db.begin_nested():
            updated = db.execute(
                update(MerchantWallet)
                .where(
                    MerchantWallet.id == wallet.id,
                    MerchantWallet.version == wallet.version,
                )
                .values(
                    balance=new_balance,
                    version=wallet.version + 1,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            if updated.rowcount != 1:
                raise conflict("账户余额更新冲突，请重试", "WALLET_VERSION_CONFLICT")
            entry = WalletLedger(
                public_id=new_token("bill_", 14),
                merchant_id=merchant_id,
                bill_type=bill_type,
                amount=amount,
                balance_after=new_balance,
                currency=payment.currency if payment is not None else "CNY",
                payment_id=payment.id if payment is not None else None,
                payment_public_id=payment.public_id if payment is not None else "",
                reference_no=(reference_no or "")[:128],
                evidence_no=(evidence_no or "")[:120],
                operator_admin_id=operator_admin_id,
                operator_name=(operator_name or "")[:80],
                reason=(reason or "")[:300],
                idempotency_key=idempotency_key,
                created_at=now,
            )
            db.add(entry)
            db.flush()
        return entry
    except IntegrityError:
        existing = db.scalar(
            select(WalletLedger).where(WalletLedger.idempotency_key == idempotency_key)
        )
        if existing is not None:
            return existing
        raise


def credit_online_recharge(db: Session, payment: Payment) -> WalletLedger:
    if not payment.beneficiary_merchant_id:
        raise conflict("充值单缺少目标商户", "RECHARGE_BENEFICIARY_MISSING")
    return _credit(
        db,
        merchant_id=payment.beneficiary_merchant_id,
        amount=payment.amount,
        bill_type=BILL_RECHARGE,
        idempotency_key=f"recharge:{payment.public_id}",
        payment=payment,
        reference_no=payment.order_no,
        reason="账户充值",
    )


def credit_admin(
    db: Session,
    *,
    merchant_id: int,
    amount: int,
    bill_type: str,
    idempotency_key: str,
    evidence_no: str = "",
    operator_admin_id: int | None = None,
    operator_name: str = "",
    reason: str = "",
) -> WalletLedger:
    if bill_type not in {BILL_ADMIN_RECHARGE, BILL_ADMIN_GIFT}:
        raise bad_request("入账类型不正确")
    if amount <= 0:
        raise bad_request("金额必须大于零")
    return _credit(
        db,
        merchant_id=merchant_id,
        amount=amount,
        bill_type=bill_type,
        idempotency_key=idempotency_key,
        evidence_no=evidence_no,
        operator_admin_id=operator_admin_id,
        operator_name=operator_name,
        reason=reason,
    )


def grant_initial_gift(db: Session, merchant: Merchant) -> WalletLedger | None:
    if merchant.initial_gift_state != "pending":
        return None
    amount = initial_gift_amount_cents(db)
    entry = None
    if amount > 0:
        entry = _credit(
            db,
            merchant_id=merchant.id,
            amount=amount,
            bill_type=BILL_SYSTEM_GIFT,
            idempotency_key=f"initial_gift:{merchant.public_id}",
            reason="新商户初始赠送",
        )
    merchant.initial_gift_state = "granted"
    db.flush()
    return entry


def serialize_ledger(entry: WalletLedger) -> dict:
    return {
        "id": entry.id,
        "public_id": entry.public_id,
        "merchant_id": entry.merchant_id,
        "bill_type": entry.bill_type,
        "bill_label": BILL_LABELS.get(entry.bill_type, entry.bill_type),
        "amount": entry.amount,
        "balance_after": entry.balance_after,
        "currency": entry.currency,
        "payment_public_id": entry.payment_public_id,
        "reference_no": entry.reference_no,
        "evidence_no": entry.evidence_no,
        "operator_name": entry.operator_name,
        "reason": entry.reason,
        "created_at": iso_utc(entry.created_at),
    }
