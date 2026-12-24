#!/bin/sh
# ============================================================
# 微码支付业务数据库迁移（Linux 入口）
# 作用：对 control 和 gateway 两个 Alembic 配置执行 upgrade head。
# 用法：
#   ./bin/migrate.sh [--env-file 文件]
# 数据库地址来自 backend/.env 或当前进程环境变量。
# 完整实现见同目录的 _servicectl.py；可用 --help 查看帮助。
# ============================================================
set -eu
ROOT=$(CDPATH= cd "$(dirname "$0")/.." && pwd)
PYTHON=${WM_PYTHON:-"$ROOT/.venv/bin/python"}
if ! command -v "$PYTHON" >/dev/null 2>&1; then
  printf 'Weimapay Python interpreter not found: %s\n' "$PYTHON" >&2
  printf '%s\n' 'Set WM_PYTHON to the deployment Python executable.' >&2
  exit 1
fi
export PYTHONUTF8=1
exec "$PYTHON" "$ROOT/bin/_servicectl.py" migrate "$@"
