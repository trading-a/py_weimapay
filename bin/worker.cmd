@echo off
rem ============================================================
rem 微码支付网关后台任务 worker（Windows 入口）
rem 作用：处理到期支付单、异步通知任务和通知重试。
rem 用法：
rem   bin\worker.cmd start [--timeout 秒] [--env-file 文件]
rem   bin\worker.cmd stop [--timeout 秒]
rem   bin\worker.cmd restart [--timeout 秒] [--env-file 文件]
rem   bin\worker.cmd status [--json]
rem   bin\worker.cmd logs [-n 行数] [-f]
rem 说明：worker 没有 HTTP 端口，status 以进程存活作为健康依据。
rem 环境变量：WM_PYTHON（Python 路径）、WM_RUNTIME_DIR（运行目录）。
rem 完整实现和选项见同目录的 _servicectl.py；可用 --help 查看帮助。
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
"%PYTHON%" "%~dp0_servicectl.py" worker %*
exit /b %ERRORLEVEL%
