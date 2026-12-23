@echo off
setlocal
cd /d "%~dp0backend"
"%~dp0.venv\Scripts\python.exe" -m uvicorn app.gateway.main:app --host 127.0.0.1 --port 8001 --proxy-headers --forwarded-allow-ips 127.0.0.1

