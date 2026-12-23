@echo off
setlocal
cd /d "%~dp0platform_admin\backend"
if not exist "..\frontend\dist\index.html" (
    echo Platform admin frontend is not built. Building it now...
    pushd "..\frontend"
    call npm run build
    if errorlevel 1 (
        popd
        exit /b 1
    )
    popd
)
"%~dp0.venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8100
