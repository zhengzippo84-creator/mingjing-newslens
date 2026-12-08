@echo off
chcp 65001 >nul
setlocal EnableExtensions
title 明镜 NewsLens
cd /d "%~dp0"

set "PY="
set "PYARGS="
set "BUNDLED=%USERPROFILE%\.dsh\dsh-runtimes\dsh-next-primary-runtime\dependencies\python\python.exe"

if exist "%BUNDLED%" (
  set "PY=%BUNDLED%"
) else (
  where py >nul 2>nul
  if not errorlevel 1 (
    set "PY=py"
    set "PYARGS=-3"
  ) else (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
  )
)

if not defined PY (
  echo.
  echo 未找到 Python。请安装 Python 3.9+，或从 DeepSeek Harness 运行时启动。
  echo.
  pause
  exit /b 1
)

"%PY%" %PYARGS% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if errorlevel 1 (
  echo.
  echo 需要 Python 3.9 或更高版本。
  echo.
  pause
  exit /b 1
)

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
echo.
echo   正在启动明镜 NewsLens...
echo   数据目录：%~dp0data
echo   关闭此窗口即可停止服务。
echo.
"%PY%" %PYARGS% server.py
if errorlevel 1 (
  echo.
  echo 服务异常退出。请查看 data\logs\newslens.log。
  pause
)
endlocal
