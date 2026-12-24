#!/bin/sh
# ============================================================
# 微码支付平台运营后台（Linux 入口，8100 端口）
# 作用：托管平台前端页面和 API，并管理进程启停、状态和日志。
# 用法：
#   ./bin/platform-admin.sh start [--timeout 秒] [--env-file 文件]
#   ./bin/platform-admin.sh stop [--timeout 秒]
#   ./bin/platform-admin.sh restart [--timeout 秒] [--env-file 文件]
#   ./bin/platform-admin.sh status [--json]
#   ./bin/platform-admin.sh logs [-n 行数] [-f]
#   ./bin/platform-admin.sh build      # 构建平台后台前端 dist
#   ./bin/platform-admin.sh init       # 初始化平台员工库和菜单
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
exec "$PYTHON" "$ROOT/bin/_servicectl.py" platform-admin "$@"
