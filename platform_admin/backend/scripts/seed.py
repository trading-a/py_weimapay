from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from admin_framework.db.session import SessionLocal
from admin_framework.services.seed import seed_all


def main() -> None:
    parser = argparse.ArgumentParser(description="写入/更新种子数据（幂等）")
    parser.add_argument("--force-admin-password", action="store_true")
    args = parser.parse_args()

    with SessionLocal() as db:
        result = seed_all(db, force_admin_password=args.force_admin_password)
    print(f"[seed] admin={result['admin_username']} menus={result['menus']}")
    if result["admin_password"]:
        print(f"[seed] admin 密码已重置为: {result['admin_password']}")


if __name__ == "__main__":
    main()
