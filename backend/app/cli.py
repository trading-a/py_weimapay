from __future__ import annotations

import argparse
import time

from app.core.db import SessionLocal, check_database, engine
from app.models import Merchant, MerchantApp, create_all_models
from app.services.notifications import run_worker_once
from app.services.payments import expire_due_payments


def init_db() -> None:
    create_all_models(engine)
    check_database()
    print("数据库表已创建。")


def worker_loop(once: bool = False) -> None:
    while True:
        db = SessionLocal()
        try:
            expired = expire_due_payments(db)
            db.commit()
            processed = run_worker_once(db)
            if once:
                print(f"expired={expired} processed={processed}")
                return
            if not expired and not processed:
                time.sleep(2)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()


def backfill_default_apps(apply: bool = False) -> None:
    """List active merchants without apps, optionally create the ordinary default."""
    from sqlalchemy import select

    from app.services.auth import add_audit
    from app.services.control import ensure_first_app

    db = SessionLocal()
    try:
        merchants = list(
            db.scalars(
                select(Merchant)
                .where(
                    Merchant.status == "active",
                    ~Merchant.id.in_(select(MerchantApp.merchant_id)),
                )
                .order_by(Merchant.id)
            )
        )
        print(f"待补建默认应用的已启用商户：{len(merchants)}")
        for merchant in merchants:
            print(f"  {merchant.id}\t{merchant.public_id}\t{merchant.name}")
        if not apply:
            print("当前为预览，未修改数据；确认后使用 --apply 执行。")
            return
        created = 0
        for merchant in merchants:
            app, was_created = ensure_first_app(db, merchant.id)
            if was_created and app is not None:
                add_audit(
                    db,
                    action="app.create",
                    actor_user_id=None,
                    actor_type="system",
                    merchant_id=merchant.id,
                    app_id=app.id,
                    target_type="app",
                    target_id=app.public_id,
                    detail="历史商户默认应用补建",
                )
                created += 1
            db.commit()
        print(f"本次创建默认应用：{created}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def assign_unowned_qrcodes(
    mappings: list[str] | None = None,
    *,
    apply: bool = False,
) -> int:
    """List or explicitly assign QR codes that have no app yet."""
    from sqlalchemy import func, select

    from app.models import QrCode
    from app.services.auth import add_audit

    db = SessionLocal()
    try:
        unowned = list(
            db.scalars(
                select(QrCode)
                .where(QrCode.app_id.is_(None))
                .order_by(QrCode.id)
            )
        )
        print(f"未归属应用的二维码：{len(unowned)}")
        for qr in unowned:
            apps = list(
                db.scalars(
                    select(MerchantApp)
                    .where(MerchantApp.merchant_id == qr.merchant_id)
                    .order_by(MerchantApp.id)
                )
            )
            print(
                f"  {qr.public_id}\t{qr.name}\t商户#{qr.merchant_id}\t"
                + "可选应用："
                + ", ".join(f"{app.public_id}({app.name})" for app in apps)
            )
        if not apply:
            print("当前为预览，未修改数据；确认后使用 --apply 并传入 --map。")
            return len(unowned)

        parsed: dict[str, str] = {}
        for item in mappings or []:
            if "=" not in item:
                raise ValueError("--map 格式必须为 <二维码公开ID>=<应用公开ID>")
            qr_public_id, app_public_id = (part.strip() for part in item.split("=", 1))
            if not qr_public_id or not app_public_id:
                raise ValueError("--map 的二维码公开ID和应用公开ID都不能为空")
            if qr_public_id in parsed and parsed[qr_public_id] != app_public_id:
                raise ValueError(f"二维码 {qr_public_id} 指定了多个不同应用")
            parsed[qr_public_id] = app_public_id
        if unowned and not parsed:
            raise ValueError("仍有未归属二维码，请使用 --map 指定归属")

        assigned = 0
        affected_apps: list[int] = []
        for qr_public_id, app_public_id in parsed.items():
            qr = db.scalar(select(QrCode).where(QrCode.public_id == qr_public_id))
            app = db.scalar(
                select(MerchantApp).where(MerchantApp.public_id == app_public_id)
            )
            if qr is None:
                raise ValueError(f"二维码不存在：{qr_public_id}")
            if app is None:
                raise ValueError(f"应用不存在：{app_public_id}")
            if qr.merchant_id != app.merchant_id:
                raise ValueError(f"二维码 {qr_public_id} 和应用 {app_public_id} 不属于同一商户")
            if qr.app_id is not None:
                if qr.app_id == app.id:
                    continue
                raise ValueError(f"二维码 {qr_public_id} 已归属其他应用，不能覆盖")
            qr.app_id = app.id
            affected_apps.append(app.id)
            add_audit(
                db,
                action="qrcode.assign_app",
                actor_user_id=None,
                actor_type="system",
                merchant_id=qr.merchant_id,
                app_id=app.id,
                target_type="qrcode",
                target_id=qr.public_id,
                detail=f"历史二维码归属：{app.name}",
            )
            assigned += 1
        if affected_apps:
            from app.services.control import republish_apps

            republish_apps(db, affected_apps)
        db.commit()
        remaining = int(
            db.scalar(
                select(func.count(QrCode.id)).where(QrCode.app_id.is_(None))
            )
            or 0
        )
        print(f"本次归属二维码：{assigned}，仍未归属：{remaining}")
        if remaining:
            print("仍有未归属二维码，请继续补充 --map；收紧迁移会阻止空归属上线。")
        return remaining
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Weimapay command line")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="创建全部业务表，部署时请使用对应的 Alembic 迁移")
    sub.add_parser("worker-once", help="处理一次到期订单与通知任务")
    sub.add_parser("worker", help="持续运行网关后台任务")
    sub.add_parser("seed-dev", help="生成仅用于开发环境的演示数据")
    backfill = sub.add_parser(
        "backfill-default-apps",
        help="列出没有应用的已启用商户，确认后幂等补建默认收款应用",
    )
    backfill.add_argument(
        "--apply", action="store_true", help="实际创建；未提供时仅预览"
    )
    assign_qr = sub.add_parser(
        "assign-unowned-qrcodes",
        help="预览或按显式映射为历史未归属二维码指定应用",
    )
    assign_qr.add_argument(
        "--map",
        action="append",
        default=[],
        metavar="QR=APP",
        help="二维码公开ID=应用公开ID，可重复指定",
    )
    assign_qr.add_argument(
        "--apply", action="store_true", help="实际写入；未提供时仅预览"
    )
    args = parser.parse_args()
    if args.command == "init-db":
        init_db()
    elif args.command == "worker-once":
        worker_loop(once=True)
    elif args.command == "worker":
        worker_loop(once=False)
    elif args.command == "seed-dev":
        from app.seed import seed_dev

        seed_dev()
    elif args.command == "backfill-default-apps":
        backfill_default_apps(apply=args.apply)
    elif args.command == "assign-unowned-qrcodes":
        remaining = assign_unowned_qrcodes(args.map, apply=args.apply)
        if args.apply and remaining:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
