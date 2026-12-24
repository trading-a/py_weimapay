@echo off
rem ============================================================
rem 微码支付全部服务一键运维（Windows 入口）
rem 作用：对 gateway、management、platform-admin、worker、ocr
rem       执行启动、停止、重启、状态查看和日志查看。
rem 用法：
rem   bin\all.cmd start [--timeout 秒] [--env-file 文件]
rem   bin\all.cmd stop [--timeout 秒]
rem   bin\all.cmd restart [--timeout 秒] [--env-file 文件]
rem   bin\all.cmd status [--json]
rem   bin\all.cmd logs [-n 每服务行数] [-f]
rem 启动按 gateway、management、platform-admin、worker、ocr 顺序；
rem 停止使用相反顺序。status 退出码 0 全部健康、1 有停止、2 有不健康。
rem 环境变量：WM_PYTHON（Python 路径）、WM_RUNTIME_DIR（运行目录）。
rem 具体实现和全部选项见同目录的 _servicectl.py；可用 --help 查看帮助。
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
