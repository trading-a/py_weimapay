#!/usr/bin/env bash
# Production process start wrapper for the direct HTTP IP:port deployment.
set -euo pipefail
ROOT=/home/weimapay/py_weimapay
cd "$ROOT"
export PATH="/home/weimapay/.nvm/versions/node/v26.13.1/bin:/home/weimapay/.local/bin:$PATH"
export WM_PYTHON="$ROOT/.venv/bin/python"

mkdir -p runtime/logs
# MySQL may still be starting when cron triggers @reboot; wait briefly for the local port.
for _ in $(seq 1 30); do
  if "$WM_PYTHON" -c "import socket; s=socket.create_connection(('127.0.0.1', 3306), 1); s.close()" 2>/dev/null; then
    break
  fi
  sleep 2
done

./bin/gateway.sh start --env-file backend/.env
./bin/management.sh start --env-file backend/.env
./bin/worker.sh start --env-file backend/.env
./bin/platform-admin.sh start --env-file platform_admin/backend/.env
if [ -x "$WM_PYTHON" ] && "$WM_PYTHON" -c 'import cnocr' >/dev/null 2>&1; then
  ./bin/ocr.sh start --env-file ocr_service/.env
else
  echo 'OCR dependencies are not installed; OCR service skipped.'
fi
