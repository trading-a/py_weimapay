@echo off
setlocal
cd /d "%~dp0backend"
"%~dp0.venv\Scripts\python.exe" -m app.cli worker

