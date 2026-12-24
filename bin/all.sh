#!/bin/sh
# ============================================================
# 微码支付全部服务一键运维（Linux 入口）
# 作用：对 gateway、management、platform-admin、worker、ocr
#       执行启动、停止、重启、状态查看和日志查看。
# 用法：
#   ./bin/all.sh start [--timeout 秒] [--env-file 文件]
#   ./bin/all.sh stop [--timeout 秒]
#   ./bin/all.sh restart [--timeout 秒] [--env-file 文件]
#   ./bin/all.sh status [--json]
#   ./bin/all.sh logs [-n 每服务行数] [-f]
# 启动按 gateway、management、platform-admin、worker、ocr 顺序；
# 停止使用相反顺序。status 退出码 0 全部健康、1 有停止、2 有不健康。
# 环境变量：WM_PYTHON（Python 路径）、WM_RUNTIME_DIR（运行目录）。
# 具体实现和全部选项见同目录的 _servicectl.py；可用 --help 查看帮助。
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
exec "$PYTHON" "$ROOT/bin/_servicectl.py" all "$@"
