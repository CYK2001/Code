# 自动化测试平台

基于 **Django 4.2 + Django REST Framework + Selenium 4 + MySQL 8.0 + Vue 3 (Element Plus)** 的 Web 自动化测试平台，对应《自动化测试工具软件需求规格说明书》V1.2 的产品实现。

核心能力：

- **用户管理**：登录（图形验证码）、会话空闲超时、登录/操作日志、用户增删改查、启停、重置密码、批量导入（CSV/XLSX）。
- **权限管理**：46 个权限点（菜单 + 操作）、4 个内置角色（admin / pm / tester / guest）、角色授权与复制、项目级数据范围（全部 / 仅参与项目）。
- **项目管理（POM）**：项目、成员、测试环境；页面对象、元素、动作步骤；版本快照、版本对比与回滚；页面元素在线探测；POM 代码导出.
- **用例 / 套件 / 计划**：用例步骤可视化编辑、JSON/XLSX 导入导出、单用例调试运行；套件组装；测试计划（手动 / Cron 定时、重试次数、邮件与 Webhook 通知）。
- **执行引擎**：独立 Worker 进程 + Selenium（Edge/Chrome/Firefox，默认无头），按任务快照执行、失败自动截图、支持重试与取消、心跳超时回收；调度器每分钟触发到期计划。
- **报告管理**：任务完成自动生成报告，HTML/PDF 导出、用例结果与步骤明细、失败截图、匿名分享链接（可设有效期）、归档、报告对比（新增失败 / 修复 / 持续失败）。

---

## 一、目录结构

```
autotest-platform/
├── backend/                     Django 后端
│   ├── config/                  settings.py / urls.py / wsgi.py
│   ├── apps/
│   │   ├── common/              渲染器、异常、分页、Token 认证、权限基类、权限点定义
│   │   ├── accounts/            用户、角色、权限、Token、日志、验证码、init_data 命令
│   │   ├── projects/            项目、成员、环境、POM 页面/元素/动作/版本、用例、套件、计划
│   │   ├── tasks/               任务、执行引擎 engine.py、探测 probe.py、Worker、Cron、调度器
│   │   └── reports/             报告生成、HTML/PDF 导出、分享、对比、通知
│   ├── static/
│   │   ├── frontend/            Vue 构建产物（由 Django 同源托管）
│   │   └── demo/                演示被测系统（login.html / app.html）
│   ├── media/                  截图、报告等运行期文件
│   ├── logs/                    platform.log
│   ├── .env                     运行配置
│   └── manage.py
├── frontend/                    Vue 3 + Vite 源码
│   └── src/                     api.js / store.js / router.js / layout / views ...
├── scripts/                     （空目录）
└── requirements.txt
```

---

## 二、环境要求

| 组件 | 版本 |
| --- | --- |
| Python | 3.11+（本机 3.13） |
| MySQL | 8.0（utf8mb4） |
| Node.js | 18+（仅重新构建前端时需要） |
| 浏览器 | Microsoft Edge 或 Chrome（Selenium 4 通过 Selenium Manager 自动匹配驱动） |

---

## 三、快速启动

### 1. 安装依赖

```bash
python -m pip install -r requirements.txt
```

### 2. 初始化 MySQL

```sql
CREATE DATABASE tplatform DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'tplatform'@'localhost' IDENTIFIED BY 'Tplatform@123';
CREATE USER 'tplatform'@'127.0.0.1' IDENTIFIED BY 'Tplatform@123';
GRANT ALL PRIVILEGES ON tplatform.* TO 'tplatform'@'localhost';
GRANT ALL PRIVILEGES ON tplatform.* TO 'tplatform'@'127.0.0.1';
FLUSH PRIVILEGES;
```

连接信息在 `backend/.env` 中修改（`DB_NAME / DB_USER / DB_PASSWORD / DB_HOST / DB_PORT`）。

### 3. 迁移与初始化数据

```bash
cd backend
python manage.py migrate
python manage.py init_data       # 幂等：写入 46 个权限点、4 个角色、默认管理员
```

默认管理员：`admin` / `Admin@123456`（首次登录后请在「个人中心」修改密码）。

### 4. 前端构建产物

仓库已包含构建产物 `backend/static/frontend/`，可直接运行。修改前端源码后重新构建：

```bash
cd frontend
npm install
npm run build                    # 输出到 ../backend/static/frontend
```

### 5. 启动服务（3 个进程）

**一键启动（推荐）**：项目根目录提供了启动脚本。Windows 双击 `start.bat`：单窗口运行——执行引擎 Worker 转后台（日志 `logs/worker.log`），Web 服务占住当前窗口，按 Ctrl+C 或关闭窗口即全部停止，并自动打开浏览器。脚本会自动选择环境：优先项目虚拟环境 `.venv`，其次探测系统 Python 是否已装依赖，都没有时提示「是否创建虚拟环境 .venv 并安装依赖？」（输入 `Y` 自动创建并安装，`N` 退出）。Git Bash / Linux 下执行 `./start.sh`（前台运行，`./start.sh -d` 后台运行，日志 `logs/start.log`），环境检测与 Y/N 交互逻辑相同。

手动方式如下：

```bash
# 进程 1：Web 服务（同时托管前端页面与 /api）
cd backend
python manage.py runserver 127.0.0.1:8000

# 进程 2：执行引擎 Worker（消费任务队列、回收超时任务、驱动调度器）
cd backend
python manage.py run_worker --concurrency 2

# （可选）进程 3：仅运行定时调度器；run_worker 默认已内置调度
cd backend
python manage.py run_scheduler
```

访问 <http://127.0.0.1:8000/>，使用 `admin / Admin@123456` 登录。

其他 Worker 参数：

```bash
python manage.py run_worker --once             # 只处理一轮后退出（适合调试/计划任务触发）
python manage.py run_worker --no-scheduler     # 不运行内置调度器
python manage.py run_scheduler --once          # 只执行一次到期检查
```

---

## 四、5 分钟上手路径

1. 进入「项目管理」→ 新建项目。
2. 「测试环境」新增环境：`Base URL` 填 `http://127.0.0.1:8000`，浏览器选 `edge`、无头模式。
3. 「页面对象」新建页面 `登录页`（类名 `LoginPage`，路由 `/demo/login.html`），添加元素：
   - `username`：`css` → `#username`
   - `password`：`css` → `#password`
   - `login_btn`：`css` → `#loginBtn`
   - `message`：`css` → `#message`
   可点击「在线探测」验证元素是否可定位，或「导出代码」查看生成的 Page Object。
4. 「页面对象」内新建动作 `登录操作`，含两步输入（username / password）与一步点击（login_btn）。
5. 「测试用例」新建用例，步骤示例：
   - 打开页面 `/demo/login.html`
   - 执行动作 `登录操作`
   - 断言 `url_contains` 期望 `/demo/app.html`
6. 在用例行点击「调试运行」并选择环境，或依次创建「测试套件 → 测试计划 → 立即执行」。
7. 在「任务中心」查看执行进度与步骤截图；完成后到「报告管理」查看报告并导出 HTML/PDF。

演示被测系统账号：`admin / 123456`（页面位于 `/demo/login.html`）。

**被测系统有验证码时如何登录**：用例不要走登录页，改用「注入Cookie」步骤绕过——先在浏览器中手工登录一次，从开发者工具（Application → Cookies）复制登录态 Cookie，然后在用例第一步添加「注入Cookie」步骤，填 `名=值`（多个用分号分隔，如 `sessionid=xxx; uid=1`），后续步骤直接「打开页面」进入业务页即可（Cookie 自动携带登录态，无需再登录）。无验证码的系统仍按普通登录步骤编写。

---

## 五、配置说明（backend/.env）

| 变量 | 说明 |
| --- | --- |
| `DEBUG` / `SECRET_KEY` / `ALLOWED_HOSTS` | Django 基础配置，生产环境务必更换 `SECRET_KEY` 并关闭 `DEBUG` |
| `DB_*` | MySQL 连接 |
| `SESSION_IDLE_MINUTES` | Token 空闲超时（分钟），默认 30 |
| `LOGIN_FAIL_LIMIT` / `LOGIN_LOCK_MINUTES` | 连续失败锁定阈值与锁定时长 |
| `CAPTCHA_ENABLED` | 登录图形验证码开关（自动化脚本可临时设为 False） |
| `WORKER_ID` / `WORKER_POLL_SECONDS` | Worker 标识与轮询间隔 |
| `TASK_HEARTBEAT_TIMEOUT_SECONDS` | 任务心跳超时（秒），超时任务被回收为 error |
| `EMAIL_*` / `DEFAULT_FROM_EMAIL` | 邮件通知；`EMAIL_HOST` 留空时打印到控制台日志 |
| `PUBLIC_BASE_URL` | 报告分享链接拼接用的站点地址 |

---

## 六、接口约定

- 请求头认证：`Authorization: Token <token>`（登录接口返回）。
- 统一响应封装：`{"code": 0, "message": "ok", "data": ...}`；业务错误时 `code` 为对应 HTTP 状态码。
- 分页结构：`{"count", "page", "page_size", "results"}`，参数 `page` / `page_size`。
- 导出参数使用 `fmt`：`?fmt=html|pdf|json|xlsx`。
- 前端与后端同源：非 `/api`、`/static`、`/media`、`/demo`、`/share` 的路径回退到 `index.html`，不使用 Nginx 反向代理。
