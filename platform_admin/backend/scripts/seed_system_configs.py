from __future__ import annotations

import sys
from pathlib import Path

ADMIN_BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ADMIN_BACKEND_DIR.parents[1]
BUSINESS_BACKEND_DIR = PROJECT_ROOT / "backend"
for path in (ADMIN_BACKEND_DIR, BUSINESS_BACKEND_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.core.db import SessionLocal
from app.services.system_configs import seed_builtin_configs


def main() -> None:
    with SessionLocal() as db:
        count = seed_builtin_configs(db)
        db.commit()
    print(f"system configs ready: {count}")


if __name__ == "__main__":
    main()
