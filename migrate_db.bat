@echo off
setlocal
cd /d "%~dp0backend"
"%~dp0.venv\Scripts\python.exe" -m alembic -c alembic-control.ini upgrade head
if errorlevel 1 exit /b %errorlevel%
"%~dp0.venv\Scripts\python.exe" -m alembic -c alembic-gateway.ini upgrade head

