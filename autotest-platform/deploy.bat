@echo off
setlocal enabledelayedexpansion
title 自动化测试平台 - 首次部署
cd /d "%~dp0"
if not exist logs mkdir logs

echo ==============================================
echo   自动化测试平台 首次部署脚本
echo   步骤：运行环境 -^> 建库建用户 -^> 迁移 -^> 初始化数据 -^> 可选启动
echo ==============================================
echo.

rem ================= 1) 准备 Python 运行环境 =================
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=%CD%\.venv\Scripts\python.exe"

if not defined PY (
    where python 2>nul | findstr /i /v "WindowsApps" >nul 2>nul
    if not errorlevel 1 (
        python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
        if not errorlevel 1 set "PY=python"
    )
)

if not defined PY (
    echo [1/4] 未检测到 Python 3.11+，正在创建虚拟环境 .venv ...
    python -m venv .venv 2>nul
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请先安装 Python 3.11+ 并加入 PATH。
        pause & exit /b 1
    )
    set "PY=%CD%\.venv\Scripts\python.exe"
)

"%PY%" -c "import django, rest_framework, pymysql, selenium" >nul 2>nul
if errorlevel 1 (
    echo [1/4] 正在安装依赖（首次约需几分钟）...
    "%PY%" -m pip install --upgrade pip -q
    "%PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络后重新运行。
        pause & exit /b 1
    )
)
echo [1/4] 运行环境就绪: %PY%
echo.

rem ================= 2) 初始化 MySQL =================
echo [2/4] 初始化数据库（需要 MySQL root 权限，已存在则自动忽略报错）
set /p ROOTPWD=请输入 MySQL root 密码: 
if "%ROOTPWD%"=="" (
    echo [错误] 密码不能为空。
    pause & exit /b 1
)

set "MYSQL=mysql"
where mysql >nul 2>nul
if errorlevel 1 (
    echo PATH 中未找到 mysql 命令。
    set /p MYSQLBIN=请输入 mysql.exe 所在目录（如 C:/Program Files\MySQL\MySQL Server 8.0\bin，直接回车退出）: 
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
"%MYSQL%" -uroot -p%ROOTPWD% --default-character-set=utf8mb4 < "%TEMP%\tplatform_init.sql"
if errorlevel 1 (
    echo [错误] 数据库初始化失败，请确认 MySQL 已启动、root 密码正确。
    pause & exit /b 1
)
del "%TEMP%\tplatform_init.sql" >nul 2>nul
echo [2/4] 数据库与账号就绪（tplatform / Tplatform@123）
echo.

rem ================= 3) 迁移 + 初始化数据 =================
cd backend
echo [3/4] 执行数据库迁移 ...
"%PY%" manage.py migrate
if errorlevel 1 (
    echo [错误] 迁移失败：请检查 backend\.env 中 DB_* 连接配置是否与本机 MySQL 一致。
    pause & exit /b 1
)
echo [3/4] 初始化权限点、角色与默认管理员 ...
"%PY%" manage.py init_data
if errorlevel 1 (
    echo [错误] 数据初始化失败。
    pause & exit /b 1
)
cd ..
echo.

rem ================= 4) 可选立即启动 =================
echo [4/4] 部署完成！默认管理员 admin / 88888888
choice /c YN /n /m "是否立即启动平台？ [Y=启动, N=退出] "
if not errorlevel 2 call start.bat
