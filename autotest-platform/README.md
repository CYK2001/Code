# 自动化测试平台

基于 **Django 4.2 + DRF + Selenium 4 + MySQL 8.0 + Vue 3 (Element Plus)** 的 Web 自动化测试平台，覆盖用户权限、项目管理、用例/套件/计划、任务执行、报告与通知的完整闭环。

---

## 一、目录结构

```
autotest-platform/
├── backend/                     Django 后端
│   ├── config/                  settings.py / urls.py / wsgi.py
│   ├── apps/                    accounts(用户权限) / projects(项目与POM) / tasks(执行引擎) / reports(报告通知) / common(公共层)
│   ├── static/frontend/         Vue 构建产物
│   ├── media/                   截图、报告等运行期文件
│   ├── logs/                    运行日志
│   ├── .env                     运行配置
│   └── manage.py
├── frontend/                    Vue 3 + Vite 源码
├── start.bat                    部署启动一体脚本
├── start.sh / stop.bat          Linux 启动 / Windows 停止脚本
└── requirements.txt
```

---

## 二、环境要求

| 组件 | 版本 |
| --- | --- |
| Python | 3.11+ |
| MySQL | 8.0 |
| Node.js | 18+ |
| 浏览器 | Edge / Chrome / Firefox |

---

## 三、快速启动

### 1. 安装依赖

```bash
python -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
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

**一键部署+启动**：Windows 双击 `start.bat`；Git Bash / Linux / macOS 执行 `./start.sh -d`。首次运行自动完成创建虚拟环境 → 装依赖 → 建库建用户 → 迁移 → 初始化数据 → 启动；日常运行自动跳过已完成步骤直接启动。

手动方式：

```bash
cd backend
python manage.py runserver 127.0.0.1:8000        # 进程 1：Web 服务
python manage.py run_worker --concurrency 2      # 进程 2：执行引擎 Worker
```

访问 <http://127.0.0.1:8000/>，默认管理员 `admin / 88888888`。

### 5. 前端构建

```bash
cd frontend
pnpm install
pnpm run build                   # 输出到 ../backend/static/frontend
```

---

## 三点五、可执行文件打包（混淆 → 加密 → PyInstaller）

构建产物为单文件 exe，业务代码先经 Cython 编译为机器码（混淆），整包（代码 + 前端静态资源）再用 AES-256-GCM 加密，最后由 PyInstaller 打包。

| 平台 | 构建命令 | 产物 |
| --- | --- | --- |
| Windows | 双击 `build_package.bat`（或 `python build_package.py`） | `build_stage/autotest-backend.exe` |
| Linux | `python3 build_package.py`（需 gcc 与 pip 包 cython/pyinstaller/ziglang） | `build_stage/autotest-backend` |

构建约 3-5 分钟，完成后自动清理全部中间文件，`build_stage/` 下只保留可执行文件。产物运行方式：

```bash
./autotest-backend migrate
./autotest-backend init_data
./autotest-backend runserver 0.0.0.0:8000      # Web 服务（runserver 会自动附带启动执行引擎 Worker）
```

需要单独部署执行引擎时：`./autotest-backend run_worker --concurrency 2`（设环境变量 `NO_WORKER=1` 可禁止 runserver 附带启动 Worker）。

说明：
- exe 首次运行时自动在旁边生成标准 `.env`（随机 `SECRET_KEY`、默认连接本机 MySQL 的 `tplatform` 库），换部署环境时直接修改这份 `.env` 即可。`media/`、`logs/` 首次运行自动生成在旁边。
- Windows 下双击 exe 等价于 `runserver`：同时启动 Web 服务与执行引擎 Worker，单文件即可完整运行。
- 迁移文件与各包 `__init__.py` 保持明文（自动生成/空文件，无业务逻辑），其余业务代码全部为机器码，且随载荷整体加密。
- 每次构建生成独立的随机 AES 密钥并编译进密钥模块（keymod.pyd），载荷需先解密才能还原代码与静态资源。

---

## 四、使用流程

1. **项目管理**：新建项目，添加项目成员并分配角色。
2. **测试环境**：配置被测系统地址、浏览器与无头模式等。
3. **页面对象**：按 POM 定义页面、元素定位与页面动作，支持在线探测、版本快照与代码导出。
4. **测试用例**：可视化编排步骤，按页面树形分组，支持导入导出与单用例调试运行。
5. **套件与计划**：套件组装用例；测试计划支持手动执行、Cron 定时、失败重试与邮件通知。
6. **任务与报告**：执行自动截图；完成后生成自包含 HTML 报告，邮件通知随附报告附件，报告可免登录分享。

> 被测系统有验证码时：用例不走登录页，改用「注入 Cookie」步骤携带登录态进入业务页。

---

## 五、配置说明 backend/.env

| 变量 | 说明 |
| --- | --- |
| `DEBUG` / `SECRET_KEY` / `ALLOWED_HOSTS` | Django 基础配置，生产环境务必更换密钥并关闭 DEBUG |
| `DB_*` | MySQL 连接 |
| `SESSION_IDLE_MINUTES` | 登录空闲超时 |
| `LOGIN_FAIL_LIMIT` / `LOGIN_LOCK_MINUTES` | 登录失败锁定 |
| `TASK_HEARTBEAT_TIMEOUT_SECONDS` | 任务心跳超时回收 |
| `EMAIL_*` | 邮件通知，通常在「系统管理 → 邮件设置」页面配置 |
| `PUBLIC_BASE_URL` | 报告分享链接使用的站点地址 |

---

## 六、接口约定

- 认证：请求头 `Authorization: Token <token>`。
- 统一响应：`{"code": 0, "message": "ok", "data": ...}`。
- 分页：`page` / `page_size`，返回 `{count, page, page_size, results}`。
- 导出：`?fmt=html|pdf|json|xlsx`。
