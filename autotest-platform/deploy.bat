@echo off
setlocal enabledelayedexpansion
title 自动化测试平台 - 部署启动一体脚本
cd /d "%~dp0"
if not exist logs mkdir logs

echo ==============================================
echo   自动化测试平台 一键部署/启动
echo   首次运行：装依赖 -^> 建库 -^> 迁移 -^> 初始化数据 -^> 启动
echo   日常运行：自动跳过已完成步骤，直接启动
echo   依赖安装使用清华 PyPI 镜像
echo ==============================================
echo.

rem ================= 1) Python 运行环境 =================
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=%CD%\.venv\Scripts\python.exe"

if not defined PY (
    where python 2>nul | findstr /i /v "WindowsApps" >nul 2>nul
    if not errorlevel 1 set "PY=python"
)

if not defined PY (
    echo [1/3] 未检测到 Python，正在创建虚拟环境 .venv ...
    python -m venv .venv 2>nul
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请先安装 Python 3.11+ 并加入 PATH 后重试。
        pause & exit /b 1
    )
    set "PY=%CD%\.venv\Scripts\python.exe"
)

"%PY%" -c "import django, rest_framework, pymysql, selenium" >nul 2>nul
if errorlevel 1 (
    echo [1/3] 正在安装依赖（清华镜像，首次约需几分钟）...
    "%PY%" -m pip install --upgrade pip -q -i https://pypi.tuna.tsinghua.edu.cn/simple
    "%PY%" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络后重新运行本脚本。
        pause & exit /b 1
    )
)
echo [1/3] 运行环境就绪: %PY%
echo.

rem ================= 2) 数据库：迁移（失败则建库重试） =================
cd backend
"%PY%" manage.py migrate >nul 2>nul
if errorlevel 1 (
    echo [2/3] 数据库尚未就绪，开始初始化（需要 MySQL root 权限）
    set /p ROOTPWD=请输入 MySQL root 密码:
    if "!ROOTPWD!"=="" (
        echo [错误] 密码不能为空。
        pause & exit /b 1
    )
    set "MYSQL=mysql"
    where mysql >nul 2>nul
    if errorlevel 1 (
        echo PATH 中未找到 mysql 命令。
        set /p MYSQLBIN=请输入 mysql.exe 所在目录（如 C:\Program Files\MySQL\MySQL Server 8.0\bin，直接回车退出）:
        if "!MYSQLBIN!"=="" ( echo 已取消。 & pause & exit /b 1 )
        set "MYSQL=!MYSQLBIN!\mysql"
    )
    > "%TEMP%\tplatform_init.sql" (
        echo CREATE DATABASE IF NOT EXISTS tplatform DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
        echo CREATE USER IF NOT EXISTS 'tplatform'@'localhost' IDENTIFIED BY 'Tplatform@123';
        echo CREATE USER IF NOT EXISTS 'tplatform'@'127.0.0.1' IDENTIFIED BY 'Tplatform@123';
        echo GRANT ALL PRIVILEGES ON tplatform.* TO 'tplatform'@'localhost', 'tplatform'@'127.0.0.1';
        echo FLUSH PRIVILEGES;
    )
    "!MYSQL!" -uroot -p!ROOTPWD! --default-character-set=utf8mb4 < "%TEMP%\tplatform_init.sql"
    if errorlevel 1 (
        echo [错误] 建库失败：请确认 MySQL 已启动、root 密码正确。
        pause & exit /b 1
    )
    del "%TEMP%\tplatform_init.sql" >nul 2>nul
    echo       建库完成，重新迁移 ...
)
"%PY%" manage.py migrate
if errorlevel 1 (
    echo [错误] 迁移失败：请检查 backend\.env 中 DB_* 连接配置与本机 MySQL 是否一致。
    pause & exit /b 1
)
"%PY%" manage.py init_data
if errorlevel 1 (
    echo [错误] 数据初始化失败。
    pause & exit /b 1
)
cd ..
echo [2/3] 数据库就绪（默认管理员 admin / 88888888）
echo.

rem ================= 3) 启动服务（独立后台进程，与控制台分离） =================
echo [3/3] 启动服务 ...
powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath '%PY%' -ArgumentList 'manage.py','run_worker','--concurrency','2' -WorkingDirectory '%CD%\backend' -RedirectStandardOutput '%CD%\logs\worker.log' -RedirectStandardError '%CD%\logs\worker.err.log'" >nul 2>&1
timeout /t 2 /nobreak >nul
powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath '%PY%' -ArgumentList 'manage.py','runserver','127.0.0.1:8000','--noreload' -WorkingDirectory '%CD%\backend' -RedirectStandardOutput '%CD%\logs\web.log' -RedirectStandardError '%CD%\logs\web.err.log'" >nul 2>&1
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8000/

echo.
echo 服务已启动：Web  http://127.0.0.1:8000     日志 logs\web.log
echo            执行引擎（后台）               日志 logs\worker.log
echo.
echo 停止方法：在本窗口按任意键，或双击 stop.bat（请勿使用 Ctrl+C）
echo.
echo 按任意键停止服务并关闭窗口 ...
pause >nul
echo 正在停止服务 ...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'manage\.py' } | ForEach-Object { taskkill /F /T /PID $_.ProcessId 2>nul }" >nul 2>&1
taskkill /F /IM msedgedriver.exe >nul 2>&1
taskkill /F /IM chromedriver.exe >nul 2>&1
echo 已停止。
timeout /t 2 /nobreak >nul
