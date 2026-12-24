#!/bin/sh
# ============================================================
# 微码支付可选二维码 OCR 辅助服务（Linux 入口，8890 端口）
# 作用：按需识别二维码图片和文字，并管理进程启停、状态和日志。
# 用法：
#   ./bin/ocr.sh start [--timeout 秒] [--env-file 文件]
#   ./bin/ocr.sh stop [--timeout 秒]
#   ./bin/ocr.sh restart [--timeout 秒] [--env-file 文件]
#   ./bin/ocr.sh status [--json]
#   ./bin/ocr.sh logs [-n 行数] [-f]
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
exec "$PYTHON" "$ROOT/bin/_servicectl.py" ocr "$@"
