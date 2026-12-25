@echo off
rem ============================================================
rem Weimapay database migrations (Windows entry point)
rem Runs "alembic upgrade head" for the control and gateway configs.
rem Usage:
rem   bin\migrate.cmd [--env-file FILE]
rem Database URL comes from backend\.env or the current process env.
rem Full implementation and options: _servicectl.py in this directory
rem (run with --help). Keep this file pure ASCII: cmd.exe parses .cmd
rem files with the console code page and misreads UTF-8 comments.
rem ============================================================
setlocal
set "ROOT=%~dp0.."
set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
if defined WM_PYTHON set "PYTHON=%WM_PYTHON%"
if not exist "%PYTHON%" (
  echo Weimapay Python interpreter not found: "%PYTHON%" 1>&2
  echo Set WM_PYTHON to the deployment Python executable. 1>&2
  exit /b 1
)
set "PYTHONUTF8=1"
"%PYTHON%" "%~dp0_servicectl.py" migrate %*
exit /b %ERRORLEVEL%
