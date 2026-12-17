#!/usr/bin/env bash
# 自动化测试平台一键部署/启动（Git Bash / Linux / macOS）
# 首次运行：装依赖（清华镜像）-> 建库 -> 迁移 -> 初始化数据 -> 启动
# 日常运行：自动跳过已完成步骤，直接启动
# 用法：./start.sh        前台运行，Ctrl+C 停止全部
#       ./start.sh -d     后台运行（日志 logs/start.log，停止用 ./stop.sh 或 kill）
set -e
cd "$(dirname "$0")"
mkdir -p logs

MIRROR="https://pypi.tuna.tsinghua.edu.cn/simple"
probe() { "$1" -c "import django, rest_framework, pymysql, selenium" >/dev/null 2>&1; }

echo "=============================================="
echo "  自动化测试平台 一键部署/启动"
echo "=============================================="

# ---------- 1) Python 运行环境 ----------
PY=""
[ -x .venv/bin/python ] && PY=.venv/bin/python
if [ -z "$PY" ]; then
  for c in python3 python; do
    if command -v $c >/dev/null 2>&1 && probe $c; then PY=$c; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "[1/3] 未检测到可用环境，创建虚拟环境 .venv 并安装依赖（清华镜像）..."
  python3 -m venv .venv 2>/dev/null || python -m venv .venv
  .venv/bin/python -m pip install --upgrade pip -q -i "$MIRROR"
  .venv/bin/python -m pip install -r requirements.txt -i "$MIRROR"
  PY=.venv/bin/python
fi
if ! probe "$PY"; then
  echo "[1/3] 依赖不完整，使用清华镜像安装 ..."
  "$PY" -m pip install --upgrade pip -q -i "$MIRROR"
  "$PY" -m pip install -r requirements.txt -i "$MIRROR"
fi
echo "[1/3] 运行环境就绪: $PY"

# ---------- 2) 数据库：迁移（失败则建库重试） ----------
cd backend
if ! "$PY" manage.py migrate >/dev/null 2>&1; then
  echo "[2/3] 数据库尚未就绪，开始初始化（需要 MySQL root 权限）"
  read -r -p "请输入 MySQL root 密码: " ROOTPWD
  [ -z "$ROOTPWD" ] && { echo "[错误] 密码不能为空。"; exit 1; }
  MYSQL=mysql
  command -v mysql >/dev/null 2>&1 || {
    read -r -p "PATH 中未找到 mysql 命令，请输入 mysql 所在目录（直接回车退出）: " MYSQLBIN
    [ -z "$MYSQLBIN" ] && { echo "已取消。"; exit 1; }
    MYSQL="$MYSQLBIN/mysql"
  }
  "$MYSQL" -uroot -p"$ROOTPWD" --default-character-set=utf8mb4 <<'SQL'
CREATE DATABASE IF NOT EXISTS tplatform DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'tplatform'@'localhost' IDENTIFIED BY 'Tplatform@123';
CREATE USER IF NOT EXISTS 'tplatform'@'127.0.0.1' IDENTIFIED BY 'Tplatform@123';
GRANT ALL PRIVILEGES ON tplatform.* TO 'tplatform'@'localhost', 'tplatform'@'127.0.0.1';
FLUSH PRIVILEGES;
SQL
  [ $? -ne 0 ] && { echo "[错误] 建库失败：请确认 MySQL 已启动、root 密码正确。"; exit 1; }
  echo "      建库完成，重新迁移 ..."
fi
"$PY" manage.py migrate
"$PY" manage.py init_data
cd ..
echo "[2/3] 数据库就绪（默认管理员 admin / 88888888）"

# ---------- 3) 启动服务 ----------
echo "[3/3] 启动服务：Web http://127.0.0.1:8000"
if [ "$1" = "-d" ]; then
  nohup bash -c "cd backend && '$PY' manage.py run_worker --concurrency 2" > logs/worker.log 2>&1 &
  echo "Worker PID: $!（日志 logs/worker.log）"
  nohup bash -c "cd backend && '$PY' manage.py runserver 127.0.0.1:8000 --noreload" > logs/start.log 2>&1 &
  echo "Web    PID: $!（日志 logs/start.log），已后台运行"
else
  (cd backend && "$PY" manage.py run_worker --concurrency 2) > logs/worker.log 2>&1 &
  WORKER_PID=$!
  echo "Worker PID: $WORKER_PID（日志 logs/worker.log）"
  echo "Web 服务前台运行，Ctrl+C 停止全部"
  trap 'kill $WORKER_PID 2>/dev/null' EXIT
  (cd backend && exec "$PY" manage.py runserver 127.0.0.1:8000 --noreload)
fi
