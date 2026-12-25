@echo off
rem ============================================================
rem Weimapay merchant console service (Windows entry, port 8000)
rem Serves the merchant frontend and API.
rem Usage:
rem   bin\management.cmd start [--timeout SECONDS] [--env-file FILE]
rem   bin\management.cmd stop [--timeout SECONDS]
rem   bin\management.cmd restart [--timeout SECONDS] [--env-file FILE]
rem   bin\management.cmd status [--json]
rem   bin\management.cmd logs [-n LINES] [-f]
rem   bin\management.cmd build            (build merchant frontend dist)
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
"%PYTHON%" "%~dp0_servicectl.py" management %*
exit /b %ERRORLEVEL%
