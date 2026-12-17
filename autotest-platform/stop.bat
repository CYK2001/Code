@echo off
title 自动化测试平台 - 停止服务
cd /d "%~dp0"
echo 正在停止自动化测试平台（Web 服务 / 执行引擎 / 浏览器驱动）...

rem 1) 停止所有 manage.py 相关的 Python 进程（runserver 与 run_worker）
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'manage\.py' } | ForEach-Object { taskkill /F /T /PID $_.ProcessId 2>nul }" >nul 2>&1

rem 2) 清理残留的浏览器驱动进程
taskkill /F /IM msedgedriver.exe >nul 2>&1
taskkill /F /IM chromedriver.exe >nul 2>&1

echo 已停止。端口 8000 释放后即可重新运行 deploy.bat。
timeout /t 3 /nobreak >nul
