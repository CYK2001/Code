# 自动化测试平台

基于 **Django 4.2 + DRF + Selenium 4 + MySQL 8.0 + Vue 3 (Element Plus)** 的 Web 自动化测试平台，覆盖用户权限、项目管理（POM）、用例/套件/计划、任务执行、报告与通知的完整闭环。

---

## 一、目录结构

```
autotest-platform/
├── backend/                     Django 后端
│   ├── config/                  settings.py / urls.py / wsgi.py
│   ├── apps/                    accounts(用户权限) / projects(项目与POM) / tasks(执行引擎) / reports(报告通知) / common(公共层)
│   ├── static/frontend/         Vue 构建产物（由 Django 同源托管）
│   ├── media/                   截图、报告等运行期文件
│   ├── logs/                    运行日志
│   ├── .env                     运行配置
│   └── manage.py
├── frontend/                    Vue 3 + Vite 源码
├── start.bat                     部署启动一体脚本（Windows，首次部署/日常启动均用它）
├── start.sh / stop.bat           Linux 启动 / Windows 停止脚本
└── requirements.txt
```

---

## 二、环境要求

| 组件 | 版本 |
| --- | --- |
| Python | 3.11+ |
| MySQL | 8.0（utf8mb4） |
| Node.js | 18+（仅重新构建前端时需要） |
| 浏览器 | Edge / Chrome / Firefox（驱动自动匹配） |

---

## 三、快速启动

### 1. 安装依赖

```bash
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 2. 初始化 MySQL

```sql
CREATE DATABASE tplatform DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'tplatform'@'localhost' IDENTIFIED BY 'Tplatform@123';
CREATE USER 'tplatform'@'127.0.0.1' IDENTIFIED BY 'Tplatform@123';
GRANT ALL PRIVILEGES ON tplatform.* TO 'tplatform'@'localhost', 'tplatform'@'127.0.0.1';
FLUSH PRIVILEGES;
```

连接信息在 `backend/.env` 中修改。

### 3. 迁移与初始化数据

```bash
cd backend
python manage.py migrate
python manage.py init_data       # 写入权限点、内置角色与默认管理员
```

### 4. 启动服务

**一键部署+启动（推荐）**：Windows 双击 `start.bat`；Git Bash / Linux / macOS 执行 `./start.sh`（加 `-d` 后台运行）。首次运行自动完成创建虚拟环境 → 装依赖（阿里云镜像）→ 建库建用户（提示输入 MySQL root 密码，已存在则跳过）→ 迁移 → 初始化数据 → 启动；日常运行自动跳过已完成步骤直接启动。

手动方式：

```bash
cd backend
python manage.py runserver 127.0.0.1:8000        # 进程 1：Web 服务（托管页面与 /api）
python manage.py run_worker --concurrency 2      # 进程 2：执行引擎 Worker（内置定时调度）
```

访问 <http://127.0.0.1:8000/>，默认管理员 `admin / 88888888`。

### 5. 前端构建（修改源码后）

```bash
cd frontend
pnpm install
pnpm run build                   # 输出到 ../backend/static/frontend
```

---

## 四、使用流程

1. **项目管理**：新建项目，添加项目成员并分配角色（项目管理员 / 测试工程师 / 只读访客；项目管理员唯一，可转交）。
2. **测试环境**：配置被测系统地址、浏览器与无头模式等。
3. **页面对象**：按 POM 定义页面、元素定位与页面动作，支持在线探测（可携带登录 Cookie）、版本快照与代码导出。
4. **测试用例**：可视化编排步骤，按页面树形分组，支持导入导出与单用例调试运行。
5. **套件与计划**：套件组装用例；测试计划支持手动执行、Cron 定时、失败重试与邮件通知（通知人从项目成员中选择）。
6. **任务与报告**：执行自动截图；完成后生成自包含 HTML 报告，邮件通知随附报告附件，报告可免登录分享（30 天链接）。

> 被测系统有验证码时：用例不走登录页，改用「注入 Cookie」步骤携带登录态进入业务页。

---

## 五、配置说明（backend/.env）

| 变量 | 说明 |
| --- | --- |
| `DEBUG` / `SECRET_KEY` / `ALLOWED_HOSTS` | Django 基础配置，生产环境务必更换密钥并关闭 DEBUG |
| `DB_*` | MySQL 连接 |
| `SESSION_IDLE_MINUTES` | 登录空闲超时（默认 30 分钟） |
| `LOGIN_FAIL_LIMIT` / `LOGIN_LOCK_MINUTES` | 登录失败锁定 |
| `TASK_HEARTBEAT_TIMEOUT_SECONDS` | 任务心跳超时回收 |
| `EMAIL_*` | 邮件通知（通常在「系统管理 → 邮件设置」页面配置，此项作回落） |
| `PUBLIC_BASE_URL` | 报告分享链接使用的站点地址 |

---

## 六、接口约定

- 认证：请求头 `Authorization: Token <token>`（登录接口返回）。
- 统一响应：`{"code": 0, "message": "ok", "data": ...}`。
- 分页：`page` / `page_size`，返回 `{count, page, page_size, results}`。
- 导出：`?fmt=html|pdf|json|xlsx`。
