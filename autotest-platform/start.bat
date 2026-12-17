@echo off
set DBG=logs\start_debug.log
echo ===== run %DATE% %TIME% =====>>"%DBG%"
title 自动化测试平台 - 一键启动
cd /d "%~dp0"
if not exist logs mkdir logs

echo ==============================================
echo   自动化测试平台 一键启动（单窗口）
echo   Web 服务 : http://127.0.0.1:8000 （本窗口前台运行）
echo   执行引擎 : run_worker --concurrency 2 （后台，日志 logs\worker.log）
echo ==============================================
echo.

echo [dbg] start>>"%DBG%"
rem ---- 1) 优先使用项目虚拟环境 .venv ----
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=%CD%\.venv\Scripts\python.exe"

echo [dbg] venv PY=[%PY%]>>"%DBG%"
rem ---- 2) 探测系统 Python（跳过 Windows 商店占位程序）----
if not defined PY (
    where python 2>nul | findstr /i /v "WindowsApps" >nul 2>nul
    if not errorlevel 1 (
        python -c "import django, rest_framework, pymysql, selenium" >nul 2>nul
        if not errorlevel 1 set "PY=python"
    )
)

echo [dbg] sysprobe PY=[%PY%] el=%ERRORLEVEL%>>"%DBG%"
rem ---- 3) 兜底：本机已知解释器 ----
if not defined PY (
    if exist "C:\Users\DPLSLAB\.workbuddy\binaries\python\versions\3.13.12\python.exe" set "PY=C:\Users\DPLSLAB\.workbuddy\binaries\python\versions\3.13.12\python.exe"
)

echo [dbg] fallback PY=[%PY%]>>"%DBG%"
rem ---- 4) 都不可用：询问是否创建虚拟环境并安装依赖 ----
if not defined PY (
    echo 未检测到可用的运行环境（需要 Django / DRF / PyMySQL / Selenium 依赖）。
    choice /c YN /n /m "是否现在创建虚拟环境 .venv 并安装依赖？ [Y=安装, N=退出] "
    if errorlevel 2 (
        echo 已取消。可稍后手动执行：python -m pip install -r requirements.txt
        pause
        exit /b 1
    )
    echo.
    echo 正在创建虚拟环境 .venv ...
    python -m venv .venv
    if errorlevel 1 ( echo 虚拟环境创建失败。 & pause & exit /b 1 )
    echo 正在安装依赖（首次约需几分钟，请保持网络畅通）...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip -q
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 ( echo 依赖安装失败，请检查网络后重新运行本脚本。 & pause & exit /b 1 )
    echo 环境安装完成。
    set "PY=%CD%\.venv\Scripts\python.exe"
)

"%PY%" -c "import django, rest_framework, pymysql, selenium" >nul 2>nul
if errorlevel 1 (
    echo [错误] 环境依赖不完整，请执行："%PY%" -m pip install -r requirements.txt
    pause
    exit /b 1
)
echo [dbg] ready PY=[%PY%]>>"%DBG%"
echo 使用解释器: %PY%
echo.

echo [dbg] before-cd-backend>>"%DBG%"
cd backend
echo [dbg] after-cd-backend>>"%DBG%"
echo [1/2] 启动执行引擎（日志 logs\worker.log）...
start "" /b "%PY%" manage.py run_worker --concurrency 2 > ..\logs\worker.log 2>&1

echo [2/2] 启动 Web 服务（在本窗口按 Ctrl+C 停止服务与引擎；若窗口未关闭，可运行 stop.bat 强制清理）...
timeout /t 2 /nobreak >nul
"%PY%" manage.py runserver 127.0.0.1:8000 --noreload

rem Ctrl+C 退出后兜底清理残留的浏览器驱动进程
taskkill /F /IM msedgedriver.exe >nul 2>&1
taskkill /F /IM chromedriver.exe >nul 2>&1
