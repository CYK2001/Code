@echo off
cd /d %~dp0backend
..\.venv\Scripts\python.exe patch_nuitka.py
..\.venv\Scripts\python.exe -m nuitka --standalone --onefile --assume-yes-for-downloads --output-dir=build --output-filename=autotest-backend.exe --include-package=config --include-package=apps --include-package=django --include-package-data=django --include-package=rest_framework --include-package-data=rest_framework --include-package=selenium --include-package-data=selenium --include-package=openpyxl --include-package-data=openpyxl --include-package=whitenoise --include-package-data=whitenoise --include-package=cryptography --include-package-data=cryptography --include-package=pymysql --include-data-dir=static=static main.py
pause
