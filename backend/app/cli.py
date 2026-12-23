from __future__ import annotations

import argparse
import time

from app.core.db import SessionLocal, check_database, engine
from app.models import create_all_models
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
            from app.gateway.auth import cleanup_nonces

            cleanup_nonces(db)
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Weimapay command line")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="创建全部业务表，部署时请使用对应的 Alembic 迁移")
    sub.add_parser("worker-once", help="处理一次到期订单与通知任务")
    sub.add_parser("worker", help="持续运行网关后台任务")
    sub.add_parser("seed-dev", help="生成仅用于开发环境的演示数据")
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


if __name__ == "__main__":
    main()
