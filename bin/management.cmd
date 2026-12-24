@echo off
rem ============================================================
rem 微码支付商户后台服务（Windows 入口，8000 端口）
rem 作用：托管商户前端页面和 API，并管理进程启停、状态和日志。
rem 用法：
rem   bin\management.cmd start [--timeout 秒] [--env-file 文件]
rem   bin\management.cmd stop [--timeout 秒]
rem   bin\management.cmd restart [--timeout 秒] [--env-file 文件]
rem   bin\management.cmd status [--json]
rem   bin\management.cmd logs [-n 行数] [-f]
rem   bin\management.cmd build          rem 构建商户前端 dist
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
"%PYTHON%" "%~dp0_servicectl.py" management %*
exit /b %ERRORLEVEL%
