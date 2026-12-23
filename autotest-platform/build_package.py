"""autotest-platform 后端三步打包：Cython 混淆 -> AES 加密 -> PyInstaller。

产物：build_stage/autotest-backend.exe（单文件）
运行约定：exe 首次运行自动生成 .env；media/logs 自动生成在 exe 旁；代码与静态资源加密内嵌。
"""
import concurrent.futures
import hashlib
import io
import os
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / 'backend'
STAGE = ROOT / 'build_stage'
FROZEN = STAGE / 'frozen_src'
PYEXE = sys.executable


def find_zig():
    try:
        import ziglang
        return Path(ziglang.__file__).parent / 'zig.exe'
    except ImportError:
        pass
    cache = Path.home() / 'AppData' / 'Local' / 'Nuitka' / 'Nuitka' / 'Cache' / 'downloads' / 'pip'
    for zig in sorted(cache.rglob('ziglang/zig.exe'), key=lambda p: p.stat().st_mtime, reverse=True):
        return zig
    raise SystemExit('未找到 zig 编译器，请先安装：pip install ziglang')


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


# ---------------------------------------------------------------- 步骤 0：准备暂存目录
RUNTIME_NAMES = ('.env', 'media', 'logs')


def step_prepare():
    runtime_bak = ROOT / 'build_stage_runtime_bak'
    if STAGE.exists():
        # 运行时数据（.env/media/logs）先搬出去，防止被整体清空误删
        if runtime_bak.exists():
            shutil.rmtree(runtime_bak, ignore_errors=True)
        runtime_bak.mkdir()
        for name in RUNTIME_NAMES:
            p = STAGE / name
            if p.exists():
                shutil.move(str(p), str(runtime_bak / name))
        subprocess.run(['cmd', '/c', 'rmdir', '/s', '/q', str(STAGE)], check=False)
        shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir(exist_ok=True)
    for name in RUNTIME_NAMES:
        p = runtime_bak / name
        if p.exists():
            shutil.move(str(p), str(STAGE / name))
    shutil.rmtree(runtime_bak, ignore_errors=True)
    FROZEN.mkdir(parents=True)
    for pkg in ('config', 'apps'):
        shutil.copytree(
            BACKEND / pkg, FROZEN / pkg,
            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'),
        )
    # 静态资源放入代码树，运行时随代码一起解密，BASE_DIR/static 天然生效
    shutil.copytree(BACKEND / 'static', FROZEN / 'static')

    # settings.py 补丁：.env/media/logs 定位到 exe 目录（PLATFORM_HOME），代码目录仍是 BASE_DIR
    s = FROZEN / 'config' / 'settings.py'
    text = s.read_text(encoding='utf-8')
    repl = [
        ("_load_env(BASE_DIR / '.env')",
         "_load_env(Path(os.environ['PLATFORM_HOME']) / '.env' if os.environ.get('PLATFORM_HOME') else BASE_DIR / '.env')"),
        ("MEDIA_ROOT = BASE_DIR / 'media'",
         "MEDIA_ROOT = Path(os.environ.get('PLATFORM_HOME') or BASE_DIR) / 'media'"),
        ("'filename': str(BASE_DIR / 'logs' / 'platform.log'),",
         "'filename': str(Path(os.environ.get('PLATFORM_HOME') or BASE_DIR) / 'logs' / 'platform.log'),"),
        ("(BASE_DIR / 'logs').mkdir(exist_ok=True)",
         "(Path(os.environ.get('PLATFORM_HOME') or BASE_DIR) / 'logs').mkdir(parents=True, exist_ok=True)"),
    ]
    for old, new in repl:
        assert old in text, f'settings.py 补丁点缺失: {old}'
        text = text.replace(old, new)
    s.write_text(text, encoding='utf-8')
    py_files = sorted(FROZEN.rglob('*.py'))
    log(f'暂存完成：{len(py_files)} 个 .py，static {sum(1 for _ in (FROZEN / "static").rglob("*"))} 个文件')


# ---------------------------------------------------------------- 步骤 1：Cython 混淆
def step_cythonize(py_files):
    for f in py_files:
        r = subprocess.run([PYEXE, '-m', 'cython', '-3', str(f)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit(f'Cython 失败: {f}\n{r.stderr[-1500:]}')
    log(f'Cython 转译完成：{len(py_files)} 个 .c')


# ---------------------------------------------------------------- 步骤 2：zig 编译 .pyd
def compile_one(args):
    zig, c_file = args
    pyd = c_file.with_suffix('.pyd')
    r = subprocess.run(
        [str(zig), 'cc', '-O2', '-shared', '-o', str(pyd), str(c_file),
         '-I' + str(INCLUDE_DIR), str(LIBS_DIR / ('python%d%d.lib' % sys.version_info[:2]))],
        capture_output=True, text=True)
    if r.returncode != 0 or not pyd.exists():
        return (c_file, r.stderr[-800:])
    return None


INCLUDE_DIR = Path(sysconfig.get_paths()['include'])
LIBS_DIR = Path(sys.base_prefix) / 'libs'


def step_compile(zig):
    c_files = sorted(FROZEN.rglob('*.c'))
    log(f'开始编译 {len(c_files)} 个 C 文件（4 并发）...')
    failed = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for res in ex.map(compile_one, [(zig, c) for c in c_files]):
            if res:
                failed.append(res)
    if failed:
        for f, err in failed[:5]:
            print(f'--- {f}\n{err}')
        raise SystemExit(f'{len(failed)} 个模块编译失败')
    log('pyd 编译完成，业务源码已全部转为机器码（中间文件不入载荷）')


def _payload_files():
    """载荷文件清单：排除 .c 中间产物与已混淆的业务 .py（保留 __init__.py、migrations）。"""
    for item in sorted(FROZEN.rglob('*')):
        if not item.is_file():
            continue
        if item.name == 'keymod.pyx' or item.suffix == '.c':
            continue
        if item.suffix == '.py' and item.name != '__init__.py' and 'migrations' not in item.parts:
            continue
        yield item


# ---------------------------------------------------------------- 步骤 3：AES-256-GCM 加密载荷
DEFAULT_ENV_TEMPLATE = '''# ---- 平台后端运行配置（首次运行自动生成，部署时按需修改） ----
DEBUG=False
SECRET_KEY={secret}
ALLOWED_HOSTS=*

# MySQL 8.0
DB_NAME=tplatform
DB_USER=tplatform
DB_PASSWORD=Tplatform@123
DB_HOST=127.0.0.1
DB_PORT=3306

# 会话与安全
SESSION_IDLE_MINUTES=30
LOGIN_FAIL_LIMIT=5
LOGIN_LOCK_MINUTES=15
CAPTCHA_ENABLED=True
PASSWORD_MIN_LENGTH=8

# 执行引擎
WORKER_ID=
WORKER_POLL_SECONDS=2
TASK_HEARTBEAT_TIMEOUT_SECONDS=300
SCREENSHOT_DIR=

# 邮件（留空则使用控制台输出）
EMAIL_HOST=
EMAIL_PORT=465
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
EMAIL_USE_SSL=True
DEFAULT_FROM_EMAIL=autotest@localhost

# 前端访问后端的地址（用于分享链接拼接）
PUBLIC_BASE_URL=http://127.0.0.1:8000
'''

LAUNCHER_BODY = '''\
import hashlib
import io
import os
import shutil
import sys
import tarfile
import tempfile
import time


def _ensure_env(home):
    """exe 旁没有 .env 时，自动生成一份标准配置（随机 SECRET_KEY）。"""
    env = os.path.join(home, '.env')
    if not os.path.exists(env):
        import secrets
        with open(env, 'w', encoding='utf-8') as f:
            f.write(DEFAULT_ENV.format(secret=secrets.token_hex(24)))


def _extract():
    blob = open(os.path.join(sys._MEIPASS, 'payload.enc'), 'rb').read()
    from keymod import PAYLOAD_KEY
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    raw = AESGCM(PAYLOAD_KEY).decrypt(blob[:12], blob[12:], None)
    digest = hashlib.sha256(raw).hexdigest()
    tmp = tempfile.gettempdir()
    root = os.path.join(tmp, 'atb_frozen_' + digest[:16])
    marker = os.path.join(root, '.extracted')
    if not os.path.exists(marker):
        shutil.rmtree(root, ignore_errors=True)
        os.makedirs(root, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as t:
            t.extractall(root)
        open(marker, 'w').write(digest)
    return root


def _cleanup_old():
    now = time.time()
    tmp = tempfile.gettempdir()
    for name in os.listdir(tmp):
        if name.startswith('atb_frozen_') and '.' not in name:
            p = os.path.join(tmp, name)
            try:
                if now - os.path.getmtime(p) > 7 * 86400:
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass


def main():
    home = os.path.dirname(os.path.abspath(sys.executable))
    _ensure_env(home)
    os.environ.setdefault('PLATFORM_HOME', home)
    sys.path.insert(0, _extract())
    os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
    args = sys.argv[1:] or ['runserver']
    if args[0] == 'runserver':
        if '--noreload' not in args:
            args.append('--noreload')
    sys.argv = ['autotest-backend'] + args
    import django
    django.setup()
    if args[0] == 'runserver' and os.environ.get('NO_WORKER', '') != '1':
        import threading
        from django.core.management import call_command

        def _worker():
            try:
                call_command('run_worker')
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True, name='run_worker').start()
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    _cleanup_old()
    main()
'''


def launcher_source():
    return 'DEFAULT_ENV = ' + repr(DEFAULT_ENV_TEMPLATE) + '\n\n\n' + LAUNCHER_BODY


def step_encrypt():
    key = os.urandom(32)
    (FROZEN / 'keymod.pyx').write_text(
        'PAYLOAD_KEY = bytes([' + ', '.join(str(b) for b in key) + '])\n', encoding='ascii')
    r = subprocess.run([PYEXE, '-m', 'cython', '-3', str(FROZEN / 'keymod.pyx')],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f'keymod Cython 失败: {r.stderr[-800:]}')
    r = subprocess.run(
        [str(find_zig()), 'cc', '-O2', '-shared', '-o', str(STAGE / 'keymod.pyd'),
         str(FROZEN / 'keymod.c'), '-I' + str(INCLUDE_DIR),
         str(LIBS_DIR / ('python%d%d.lib' % sys.version_info[:2]))],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f'keymod zig 失败: {r.stderr[-800:]}')

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        for item in _payload_files():
            t.add(item, arcname=str(item.relative_to(FROZEN)))
    payload = buf.getvalue()
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    enc = nonce + AESGCM(key).encrypt(nonce, payload, None)
    (STAGE / 'payload.enc').write_bytes(enc)
    (STAGE / 'launcher.py').write_text(launcher_source(), encoding='utf-8')
    log(f'AES 加密完成：载荷 {len(payload) // 1024}KB -> 加密后 {len(enc) // 1024}KB')


# ---------------------------------------------------------------- 步骤 4：PyInstaller 打包
def step_pyinstaller():
    cmd = [PYEXE, '-m', 'PyInstaller', '--onefile', '--noconfirm',
           '--name', 'autotest-backend',
           '--distpath', str(STAGE / 'dist'), '--workpath', str(STAGE / 'work'),
           '--specpath', str(STAGE),
           '--add-binary', f'{STAGE / "keymod.pyd"};.',
           '--add-data', f'{STAGE / "payload.enc"};.',
           '--collect-all', 'django', '--collect-all', 'rest_framework',
           '--collect-all', 'selenium', '--collect-all', 'openpyxl',
           '--collect-all', 'whitenoise', '--collect-all', 'pymysql',
           '--collect-all', 'cryptography', '--collect-all', 'docx',
           # 业务代码已 Cython 化，PyInstaller 静态扫描不到其中的懒加载 import，需显式声明
           '--hidden-import', 'email.mime.application',
           '--hidden-import', 'email.mime.text',
           '--hidden-import', 'email.mime.multipart',
           '--hidden-import', 'email.mime.base',
           '--hidden-import', 'email.mime.audio',
           '--hidden-import', 'email.utils',
           '--hidden-import', 'email.header',
           '--hidden-import', 'smtplib',
           '--hidden-import', 'zipfile',
           '--hidden-import', 'glob',
           '--hidden-import', 'urllib.parse',
           str(STAGE / 'launcher.py')]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not (STAGE / 'dist' / 'autotest-backend.exe').exists():
        print(r.stdout[-2000:])
        print(r.stderr[-2000:])
        raise SystemExit('PyInstaller 打包失败')
    size = (STAGE / 'dist' / 'autotest-backend.exe').stat().st_size // 1024 // 1024
    log(f'PyInstaller 打包完成：autotest-backend.exe {size}MB')


def step_collect_and_clean():
    """exe 放在 build_stage 根目录；清理构建中间文件，保留运行时数据（.env、media/、logs/）。"""
    final = STAGE / 'autotest-backend.exe'
    shutil.copy2(STAGE / 'dist' / 'autotest-backend.exe', final)
    keep = {'autotest-backend.exe', '.env', 'media', 'logs'}
    for child in STAGE.iterdir():
        if child.name in keep:
            continue
        if child.is_dir():
            subprocess.run(['cmd', '/c', 'rmdir', '/s', '/q', str(child)], check=False)
        else:
            subprocess.run(['cmd', '/c', 'del', '/f', '/q', str(child)], check=False)
    left = sorted(p.name for p in STAGE.iterdir())
    if set(left) - keep:
        raise SystemExit(f'中间文件清理异常，目录内容: {left}')
    log(f'清理完成，最终产物: {final}')


def main():
    t0 = time.time()
    step_prepare()
    py_files = [f for f in sorted(FROZEN.rglob('*.py'))
                if f.name != '__init__.py' and 'migrations' not in f.parts]
    step_cythonize(py_files)
    step_compile(find_zig())
    step_encrypt()
    step_pyinstaller()
    step_collect_and_clean()
    log(f'全部完成，总耗时 {(time.time() - t0) / 60:.1f} 分钟')


if __name__ == '__main__':
    main()
