@echo off
setlocal
cd /d "%~dp0platform_admin\backend"
"%~dp0.venv\Scripts\python.exe" scripts\init_db.py
if errorlevel 1 exit /b 1
"%~dp0.venv\Scripts\python.exe" scripts\seed_payment_menus.py
if errorlevel 1 exit /b 1
"%~dp0.venv\Scripts\python.exe" scripts\bootstrap_platform_admin.py
if errorlevel 1 exit /b 1
echo Platform admin initialized.

