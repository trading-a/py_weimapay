@echo off
setlocal
cd /d "%~dp0platform_admin\frontend"
call npm run dev -- --host 127.0.0.1 --port 5174

