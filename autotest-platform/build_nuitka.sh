#!/bin/sh
cd "$(dirname "$0")/backend"
if [ ! -f ../.venv/bin/python ]; then
  python3 -m venv ../.venv
fi
../.venv/bin/python -m pip install -i https://mirrors.aliyun.com/pypi/simple/ -r ../requirements.txt nuitka zstandard
../.venv/bin/python -m nuitka --standalone --onefile --assume-yes-for-downloads --output-dir=build --output-filename=autotest-backend --include-package=config --include-package=apps --include-package=django --include-package-data=django --include-package=rest_framework --include-package-data=rest_framework --include-package=selenium --include-package-data=selenium --include-package=openpyxl --include-package-data=openpyxl --include-package=whitenoise --include-package-data=whitenoise --include-package=cryptography --include-package-data=cryptography --include-package=pymysql --include-data-dir=static=static main.py
