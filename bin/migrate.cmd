@echo off
rem ============================================================
rem 微码支付业务数据库迁移（Windows 入口）
rem 作用：对 control 和 gateway 两个 Alembic 配置执行 upgrade head。
rem 用法：
rem   bin\migrate.cmd [--env-file 文件]
rem 数据库地址来自 backend\.env 或当前进程环境变量。
rem 完整实现见同目录的 _servicectl.py；可用 --help 查看帮助。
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
