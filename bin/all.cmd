@echo off
rem ============================================================
rem Weimapay all-service control (Windows entry point)
rem Starts, stops, restarts, and shows status/logs for gateway,
rem management, platform-admin, worker and ocr.
rem Usage:
rem   bin\all.cmd start [--timeout SECONDS] [--env-file FILE]
rem   bin\all.cmd stop [--timeout SECONDS]
rem   bin\all.cmd restart [--timeout SECONDS] [--env-file FILE]
rem   bin\all.cmd status [--json]
rem   bin\all.cmd logs [-n LINES_PER_SERVICE] [-f]
rem Start order: gateway, management, platform-admin, worker, ocr.
rem Stop order is reversed. status exit code: 0 all healthy,
rem 1 something stopped, 2 something unhealthy.
rem Environment: WM_PYTHON (Python path), WM_RUNTIME_DIR (runtime dir).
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
"%PYTHON%" "%~dp0_servicectl.py" all %*
exit /b %ERRORLEVEL%
