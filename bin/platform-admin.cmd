@echo off
rem ============================================================
rem Weimapay platform admin console (Windows entry, port 8100)
rem Serves the platform frontend and API.
rem Usage:
rem   bin\platform-admin.cmd start [--timeout SECONDS] [--env-file FILE]
rem   bin\platform-admin.cmd stop [--timeout SECONDS]
rem   bin\platform-admin.cmd restart [--timeout SECONDS] [--env-file FILE]
rem   bin\platform-admin.cmd status [--json]
rem   bin\platform-admin.cmd logs [-n LINES] [-f]
rem   bin\platform-admin.cmd build        (build platform frontend dist)
rem   bin\platform-admin.cmd init         (init platform staff DB and menus)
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
"%PYTHON%" "%~dp0_servicectl.py" platform-admin %*
exit /b %ERRORLEVEL%
