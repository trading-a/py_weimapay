@echo off
setlocal
cd /d "%~dp0platform_admin\backend"
"%~dp0.venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8100

