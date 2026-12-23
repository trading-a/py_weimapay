@echo off
setlocal
cd /d "%~dp0"
"%~dp0.venv\Scripts\python.exe" -m uvicorn ocr_service.app:app --host 127.0.0.1 --port 8890

