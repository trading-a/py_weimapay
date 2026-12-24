@echo off
rem ============================================================
rem 微码支付网关服务（Windows 入口）
rem 作用：启动、停止、重启、查看状态和日志。
rem 用法：
rem   bin\gateway.cmd start [--timeout 秒] [--env-file 文件]
rem   bin\gateway.cmd stop [--timeout 秒]
rem   bin\gateway.cmd restart [--timeout 秒] [--env-file 文件]
rem   bin\gateway.cmd status [--json]
rem   bin\gateway.cmd logs [-n 行数] [-f]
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
"%PYTHON%" "%~dp0_servicectl.py" gateway %*
exit /b %ERRORLEVEL%
