#!/bin/sh
# ============================================================
# 微码支付网关后台任务 worker（Linux 入口）
# 作用：处理到期支付单、异步通知任务和通知重试。
# 用法：
#   ./bin/worker.sh start [--timeout 秒] [--env-file 文件]
#   ./bin/worker.sh stop [--timeout 秒]
#   ./bin/worker.sh restart [--timeout 秒] [--env-file 文件]
#   ./bin/worker.sh status [--json]
#   ./bin/worker.sh logs [-n 行数] [-f]
# 说明：worker 没有 HTTP 端口，status 以进程存活作为健康依据。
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
exec "$PYTHON" "$ROOT/bin/_servicectl.py" worker "$@"
