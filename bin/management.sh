#!/bin/sh
# ============================================================
# 微码支付商户后台服务（Linux 入口，8000 端口）
# 作用：托管商户前端页面和 API，并管理进程启停、状态和日志。
# 用法：
#   ./bin/management.sh start [--timeout 秒] [--env-file 文件]
#   ./bin/management.sh stop [--timeout 秒]
#   ./bin/management.sh restart [--timeout 秒] [--env-file 文件]
#   ./bin/management.sh status [--json]
#   ./bin/management.sh logs [-n 行数] [-f]
#   ./bin/management.sh build          # 构建商户前端 dist
# 环境变量：WM_PYTHON（Python 路径）、WM_RUNTIME_DIR（运行目录）。
# 完整实现和选项见同目录的 _servicectl.py；可用 --help 查看帮助。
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
exec "$PYTHON" "$ROOT/bin/_servicectl.py" management "$@"
