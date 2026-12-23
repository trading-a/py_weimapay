@echo off
setlocal
cd /d "%~dp0backend"
"%~dp0.venv\Scripts\python.exe" -m uvicorn app.management.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1

