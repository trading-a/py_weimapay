from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.timeutil import now_utc


class ControlBase(DeclarativeBase):
    """商户、账号和已发布配置，由管理服务拥有。"""


class GatewayBase(DeclarativeBase):
    """支付事实、退款、通知与任务，由网关服务拥有。"""


class TimeColumns:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=now_utc, onupdate=now_utc, nullable=False
    )


class User(TimeColumns, ControlBase):
    __tablename__ = "ctl_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    platform_role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Merchant(TimeColumns, ControlBase):
    __tablename__ = "ctl_merchants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    remark: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    review_reason: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    owner_user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    initial_gift_state: Mapped[str] = mapped_column(
        String(16), default="none", nullable=False
    )
    commission_rate_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class MerchantApp(TimeColumns, ControlBase):
    __tablename__ = "ctl_apps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)

    mid: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True, index=True)
    key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)

    default_notify_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    default_return_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    allowed_domains: Mapped[str] = mapped_column(Text, default="", nullable=False)
    allowed_query_ips: Mapped[str] = mapped_column(Text, default="", nullable=False)
    allowed_channels: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    fee_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    timeout_minutes: Mapped[int] = mapped_column(Integer, default=5, nullable=False)


class AppPublication(ControlBase):
    """管理发布、网关只读的当前配置。只保存当前版本，历史留在应用审计中。"""

    __tablename__ = "ctl_app_publications"

    app_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    app_public_id: Mapped[str] = mapped_column(String(40), nullable=False)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    merchant_public_id: Mapped[str] = mapped_column(String(40), nullable=False)
    merchant_name: Mapped[str] = mapped_column(String(100), nullable=False)
    merchant_status: Mapped[str] = mapped_column(String(20), nullable=False)
    app_name: Mapped[str] = mapped_column(String(100), nullable=False)
    app_status: Mapped[str] = mapped_column(String(16), nullable=False)
    mid: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class ChannelAccount(TimeColumns, ControlBase):
    __tablename__ = "ctl_channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(60), nullable=False)
    channel_type: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider: Mapped[str] = mapped_column(String(30), default="test", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    fee_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    config_enc: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditLog(ControlBase):
    __tablename__ = "ctl_audit_logs"
    __table_args__ = (
        Index("ix_audit_scope_created", "merchant_id", "created_at"),
        Index("ix_audit_scope_app", "merchant_id", "app_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_type: Mapped[str] = mapped_column(String(24), default="merchant_user", nullable=False)
    merchant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    app_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    target_id: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ip_address: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class SystemConfig(TimeColumns, ControlBase):
    __tablename__ = "ctl_system_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    config_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    config_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_group: Mapped[str] = mapped_column(
        String(50), default="default", nullable=False, index=True
    )
    value_type: Mapped[str] = mapped_column(String(20), default="string", nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True)


class RechargeSettings(TimeColumns, ControlBase):
    """平台在线充值设置；收款商户和应用都是普通记录。"""

    __tablename__ = "ctl_recharge_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    collector_merchant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    collector_app_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    preset_amounts: Mapped[str] = mapped_column(
        Text, default="[5000,10000,50000,100000]", nullable=False
    )
    custom_amount_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    min_amount: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    max_amount: Mapped[int] = mapped_column(Integer, default=1000000, nullable=False)
    updated_by_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by_name: Mapped[str] = mapped_column(String(80), default="", nullable=False)


class BrowserSession(ControlBase):
    __tablename__ = "ctl_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    active_scope_type: Mapped[str] = mapped_column(String(16), default="patron", nullable=False)
    active_merchant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    csrf_token: Mapped[str] = mapped_column(String(80), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    ip_address: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    user_agent: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class QrCode(TimeColumns, ControlBase):
    """商户收款二维码资产；仅供展示与管理，不参与自动确认到账。"""

    __tablename__ = "ctl_qrcodes"
    __table_args__ = (
        Index("ix_qrcode_merchant_status", "merchant_id", "status"),
        Index("ix_qrcode_merchant_channel", "merchant_id", "channel"),
        Index("ix_qrcode_merchant_app", "merchant_id", "app_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    app_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    channel: Mapped[str] = mapped_column(String(40), nullable=False)
    amount_mode: Mapped[str] = mapped_column(String(16), default="any", nullable=False)
    fixed_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    decoded_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ocr_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    image_data: Mapped[bytes] = mapped_column(
        LargeBinary().with_variant(LONGBLOB(), "mysql"), nullable=False
    )
    image_mime: Mapped[str] = mapped_column(String(40), default="image/png", nullable=False)
    image_size: Mapped[int] = mapped_column(Integer, nullable=False)
    image_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    remark: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Payment(TimeColumns, GatewayBase):
    __tablename__ = "pay_payments"
    __table_args__ = (
        UniqueConstraint("app_id", "merchant_order_no", name="uq_payment_app_order"),
        UniqueConstraint("active_amount_key", name="uq_payment_active_amount"),
        Index("ix_payment_merchant_created", "merchant_id", "created_at"),
        Index("ix_payment_status_expires", "status", "expires_at"),
        Index(
            "ix_payment_qrcode_merchant_paid",
            "merchant_id",
            "qrcode_public_id",
            "paid_at",
        ),
        Index(
            "ix_payment_qrcode_app_created",
            "app_id",
            "qrcode_public_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    order_no: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    business_type: Mapped[str] = mapped_column(
        String(16), default="payment", nullable=False, index=True
    )
    beneficiary_merchant_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, index=True
    )
    app_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    app_public_id: Mapped[str] = mapped_column(String(40), nullable=False)
    merchant_order_no: Mapped[str] = mapped_column(String(128), nullable=False)
    param: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    description: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    order_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="CNY", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False, index=True)
    channel: Mapped[str | None] = mapped_column(String(40), nullable=True)
    channel_type: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qrcode_public_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    qrcode_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    qr_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    active_amount_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notify_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    return_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    extra_data: Mapped[str] = mapped_column(Text, default="", nullable=False)
    fee_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fee_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    commission_rate_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    commission_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    commission_refunded_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    refunded_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    refund_pending_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active_attempt_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    notify_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PaymentAttempt(TimeColumns, GatewayBase):
    __tablename__ = "pay_attempts"
    __table_args__ = (Index("ix_attempt_payment", "payment_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    payment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    channel: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="CNY", nullable=False)
    merchant_ref: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    provider_order_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pay_payload: Mapped[str] = mapped_column(Text, default="", nullable=False)
    error_message: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Refund(TimeColumns, GatewayBase):
    __tablename__ = "pay_refunds"
    __table_args__ = (
        UniqueConstraint("app_id", "merchant_refund_no", name="uq_refund_app_no"),
        Index("ix_refund_payment", "payment_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    payment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    app_id: Mapped[int] = mapped_column(Integer, nullable=False)
    merchant_refund_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="CNY", nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    provider_refund_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    failure_reason: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ProviderEvent(TimeColumns, GatewayBase):
    __tablename__ = "pay_provider_events"
    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_provider_event"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="received", nullable=False)
    error_message: Mapped[str] = mapped_column(String(500), default="", nullable=False)


class NotificationJob(TimeColumns, GatewayBase):
    __tablename__ = "pay_notification_jobs"
    __table_args__ = (Index("ix_notify_due", "status", "next_attempt_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    payment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    app_id: Mapped[int] = mapped_column(Integer, nullable=False)
    request_url: Mapped[str] = mapped_column(String(800), nullable=False)
    request_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class NotificationAttempt(GatewayBase):
    """每次实际投递的请求/响应数据包，供平台管理员核对商户是否收到并确认。"""

    __tablename__ = "pay_notification_attempts"
    __table_args__ = (Index("ix_notify_attempt_job", "job_id", "attempt_no"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(Integer, nullable=False)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    request_method: Mapped[str] = mapped_column(String(8), default="POST", nullable=False)
    request_url: Mapped[str] = mapped_column(String(800), default="", nullable=False)
    request_headers: Mapped[str] = mapped_column(Text, default="", nullable=False)
    request_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_headers: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_body_truncated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_message: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class AppPushLog(GatewayBase):
    """移动端收款监控调用 /appPush 的每一条请求与平台处理结果。"""

    __tablename__ = "pay_app_push_logs"
    __table_args__ = (
        Index("ix_app_push_created", "created_at"),
        Index("ix_app_push_outcome", "outcome", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mid: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    channel_type: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_text: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    timestamp_text: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), default="error", nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    response_code: Mapped[int] = mapped_column(Integer, default=-1, nullable=False)
    message: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    request_method: Mapped[str] = mapped_column(String(8), default="POST", nullable=False)
    request_url: Mapped[str] = mapped_column(String(800), default="", nullable=False)
    client_ip: Mapped[str] = mapped_column(String(45), default="", nullable=False)
    request_headers: Mapped[str] = mapped_column(Text, default="", nullable=False)
    request_params: Mapped[str] = mapped_column(Text, default="", nullable=False)
    request_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    merchant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    app_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notification_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class ManualCompletion(GatewayBase):
    """商户控制台补单的每次尝试及同步通知结果。"""

    __tablename__ = "pay_manual_completions"
    __table_args__ = (
        Index("ix_manual_completion_payment", "payment_id", "created_at"),
        Index("ix_manual_completion_merchant", "merchant_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_id: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_public_id: Mapped[str] = mapped_column(String(48), nullable=False)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False)
    app_id: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_status: Mapped[str] = mapped_column(String(24), nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    evidence_no: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    operator_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    operator_email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    operator_display_name: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    notification_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    request_method: Mapped[str] = mapped_column(String(8), default="GET", nullable=False)
    request_url: Mapped[str] = mapped_column(String(800), default="", nullable=False)
    request_headers: Mapped[str] = mapped_column(Text, default="", nullable=False)
    request_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_headers: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    response_body_truncated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class MerchantWallet(TimeColumns, GatewayBase):
    """商户预付款账户。"""

    __tablename__ = "pay_merchant_wallets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    merchant_id: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    balance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class WalletLedger(GatewayBase):
    """商户账户只追加变动记录，金额正数入账。"""

    __tablename__ = "pay_wallet_ledger"
    __table_args__ = (Index("ix_wallet_ledger_merchant_created", "merchant_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    merchant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    bill_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="CNY", nullable=False)
    payment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payment_public_id: Mapped[str] = mapped_column(String(48), default="", nullable=False)
    reference_no: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    evidence_no: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    operator_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    operator_name: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    reason: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


ALL_CONTROL_TABLES = [
    "ctl_users",
    "ctl_merchants",
    "ctl_apps",
    "ctl_app_publications",
    "ctl_channels",
    "ctl_audit_logs",
    "ctl_system_configs",
    "ctl_sessions",
    "ctl_qrcodes",
    "ctl_recharge_settings",
]
ALL_GATEWAY_TABLES = [
    "pay_payments",
    "pay_attempts",
    "pay_refunds",
    "pay_provider_events",
    "pay_notification_jobs",
    "pay_notification_attempts",
    "pay_app_push_logs",
    "pay_manual_completions",
    "pay_merchant_wallets",
    "pay_wallet_ledger",
]


def create_all_models(target_engine):  # noqa: ANN001
    ControlBase.metadata.create_all(target_engine)
    GatewayBase.metadata.create_all(target_engine)
