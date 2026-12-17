#!/usr/bin/env bash
# 自动化测试平台一键启动（Git Bash / Linux / macOS，单窗口）
# 用法：./start.sh        前台运行，Ctrl+C 停止全部
#       ./start.sh -d     后台运行（日志写入 logs/start.log）
set -e
cd "$(dirname "$0")"
mkdir -p logs

probe() { "$1" -c "import django, rest_framework, pymysql, selenium" >/dev/null 2>&1; }

PY=""
# 1) 优先使用项目虚拟环境
[ -x .venv/bin/python ] && PY=.venv/bin/python
# 2) 探测系统 Python
if [ -z "$PY" ]; then
  for c in python3 python; do
    if command -v $c >/dev/null 2>&1 && probe $c; then PY=$c; break; fi
  done
fi
# 3) 没有可用环境：询问是否创建虚拟环境
if [ -z "$PY" ]; then
  echo "未检测到可用的运行环境（需要 Django / DRF / PyMySQL / Selenium 依赖）。"
  read -r -p "是否现在创建虚拟环境 .venv 并安装依赖？[Y=安装, N=退出] " ans
  case "$ans" in
    [Yy]*)
      echo "正在创建虚拟环境 .venv ..."
      python3 -m venv .venv 2>/dev/null || python -m venv .venv
      .venv/bin/python -m pip install --upgrade pip -q
      echo "正在安装依赖（首次约需几分钟）..."
      .venv/bin/python -m pip install -r requirements.txt
      PY=.venv/bin/python ;;
    *)
      echo "已取消。可稍后手动执行：python3 -m pip install -r requirements.txt"
      exit 1 ;;
  esac
fi

if ! probe "$PY"; then
  echo "[错误] 环境依赖不完整，请执行：$PY -m pip install -r requirements.txt"
  exit 1
fi
echo "使用解释器: $PY"

# 后台启动 Worker
(cd backend && "$PY" manage.py run_worker --concurrency 2) > logs/worker.log 2>&1 &
WORKER_PID=$!
echo "Worker  PID: $WORKER_PID（日志 logs/worker.log）"

# 前台启动 Web 服务（Ctrl+C 退出后自动结束 Worker）
echo "Web 服务: http://127.0.0.1:8000 （Ctrl+C 停止全部）"
trap 'kill $WORKER_PID 2>/dev/null' EXIT
(cd backend && exec "$PY" manage.py runserver 127.0.0.1:8000 --noreload)
