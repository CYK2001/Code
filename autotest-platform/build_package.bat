@echo off
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
    echo [!] .venv not found. Run start.bat first.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -m pip install -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com -r requirements.txt cython pyinstaller ziglang
.venv\Scripts\python.exe build_package.py
pause
