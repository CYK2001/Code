"""Selenium 执行引擎：驱动浏览器按任务快照执行用例步骤并记录结果。"""
import logging
import os
import re
import subprocess
import time
import traceback
import uuid
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.tasks.models import Task, TaskCaseResult, TaskStepResult

logger = logging.getLogger('engine')

BY_MAP = {
    'id': 'id', 'css': 'css selector', 'xpath': 'xpath', 'name': 'name',
    'class_name': 'class name', 'tag_name': 'tag name',
    'link_text': 'link text', 'partial_link_text': 'partial link text',
}


class StepFailure(Exception):
    def __init__(self, message, log=''):
        super().__init__(message)
        self.message = message
        self.log = log


def resolve_url(base_url, route):
    route = (route or '').strip()
    if route.startswith('http://') or route.startswith('https://'):
        return route
    return base_url.rstrip('/') + '/' + route.lstrip('/')


# --------------------------------------------------------------------------
# 浏览器
# --------------------------------------------------------------------------
def _cached_chromedriver(kind):
    """Selenium Manager 在线解析失败时，回退使用本地已缓存的驱动（取最高版本目录）。

    实际缓存目录名带前缀：edge → msedgedriver/…/msedgedriver.exe，chrome → chromedriver/…/chromedriver.exe。
    """
    import glob
    exe_name = 'msedgedriver' if kind == 'edge' else f'{kind}driver'
    pattern = os.path.join(os.path.expanduser('~'), '.cache', 'selenium',
                           exe_name, 'win64', '*', f'{exe_name}.exe')
    hits = sorted(glob.glob(pattern))
    return hits[-1] if hits else ''


# 本引擎启动的驱动进程 PID 登记表：Ctrl+C 退出时可定向清理，不影响其他 Edge 进程
_ACTIVE_DRIVER_PIDS = set()


def register_driver_pid(driver):
    """登记驱动（msedgedriver 等）进程 PID；浏览器进程由驱动拉起，清理时按树一并结束。"""
    try:
        pid = driver.service.process.pid
        if pid:
            _ACTIVE_DRIVER_PIDS.add(pid)
    except Exception:
        pass


def unregister_driver_pid(driver):
    try:
        pid = driver.service.process.pid
        _ACTIVE_DRIVER_PIDS.discard(pid)
    except Exception:
        pass


def kill_registered_drivers():
    """强制结束本引擎登记的全部驱动进程树（含其拉起的浏览器进程）。"""
    import subprocess as _sp
    pids = list(_ACTIVE_DRIVER_PIDS)
    _ACTIVE_DRIVER_PIDS.clear()
    for pid in pids:
        try:
            _sp.run(['taskkill', '/T', '/F', '/PID', str(pid)],
                    creationflags=_sp.CREATE_NO_WINDOW,
                    stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, timeout=10)
        except Exception:
            pass
    return pids


def create_driver(env_cfg):
    browser = (env_cfg or {}).get('browser', 'edge')
    headless = (env_cfg or {}).get('headless', True)
    wait_timeout = int((env_cfg or {}).get('timeout') or 10)
    if browser == 'chrome':
        from selenium.webdriver import Chrome as Driver
        from selenium.webdriver.chrome.options import Options
        options = Options()
    elif browser == 'firefox':
        from selenium.webdriver import Firefox as Driver
        from selenium.webdriver.firefox.options import Options
        options = Options()
        if headless:
            options.add_argument('-headless')
    else:
        from selenium.webdriver import Edge as Driver
        from selenium.webdriver.edge.options import Options
        options = Options()
    if browser != 'firefox' and headless:
        options.add_argument('--headless=new')
    if browser != 'firefox':
        options.add_argument('--disable-gpu')
        options.add_argument('--no-sandbox')
        options.add_argument('--window-size=1440,900')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--lang=zh-CN')
        # 被测平台常见自签名/过期证书：忽略证书错误，避免「你的连接不是专用连接」拦截页面
        options.add_argument('--ignore-certificate-errors')
        options.set_capability('acceptInsecureCerts', True)
    if browser in ('edge', 'chrome'):
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver import Edge as _Edge, Chrome as _Chrome
        # 驱动进程用独立隐藏窗口启动：不附着启动器控制台，
        # 否则 Ctrl+C 停止服务时 msedgedriver 仍挂在该控制台上，窗口会一直关不掉
        driver_log = os.path.join(settings.BASE_DIR, '..', 'logs', f'{exe_name_log(browser)}.log')
        _svc_kw = dict(log_output=driver_log,
                       popen_kw={'creation_flags': subprocess.CREATE_NO_WINDOW})
        # 缓存优先 -> 在线解析 -> 缓存重试：任一路径失败都换下一条，消除瞬时抖动
        exe = _cached_chromedriver(browser)
        fast_cls = _Edge if browser == 'edge' else _Chrome
        attempts = []
        if exe:
            attempts.append(('本地缓存驱动', lambda: fast_cls(options=options,
                                    service=Service(executable_path=exe, **_svc_kw))))
        attempts.append(('Selenium Manager 在线解析', lambda: Driver(options=options)))
        if exe:
            attempts.append(('本地缓存驱动(重试)', lambda: fast_cls(options=options,
                                    service=Service(executable_path=exe, **_svc_kw))))
        last_exc = None
        for i, (name, factory) in enumerate(attempts):
            try:
                driver = factory()
                logger.info('浏览器驱动启动成功（%s）', name)
                register_driver_pid(driver)
                driver.set_page_load_timeout(max(30, wait_timeout * 3))
                driver.implicitly_wait(0)
                return driver
            except Exception as exc:
                last_exc = exc
                logger.warning('驱动启动失败（%s）：%s', name, exc)
                time.sleep(1.5 + i * 1.5)
        raise last_exc
    driver = Driver(options=options)
    driver.set_page_load_timeout(max(30, wait_timeout * 3))
    driver.implicitly_wait(0)
    return driver


def _locator(spec):
    from selenium.webdriver.common.by import By
    by_name = BY_MAP.get(spec.get('locator_type', 'css'), 'css selector')
    by = {
        'id': By.ID, 'css selector': By.CSS_SELECTOR, 'xpath': By.XPATH, 'name': By.NAME,
        'class name': By.CLASS_NAME, 'tag name': By.TAG_NAME,
        'link text': By.LINK_TEXT, 'partial link text': By.PARTIAL_LINK_TEXT,
    }[by_name]
    return by, spec.get('locator_value', '')


DYNAMIC_ID_RE = re.compile(r'el-id-\d+-\d+')


def exe_name_log(browser):
    return f'{browser}driver'


def _first_visible_match(locator, require_enabled=False):
    """在所有匹配元素中取第一个可见的（而非 DOM 顺序第一个）。

    组件库页面常存在多个同 placeholder 的输入框（如登录页的账号/手机号两个标签页），
    DOM 顺序第一个可能位于隐藏标签页中，导致永远等不到可见。
    """
    from selenium.common.exceptions import StaleElementReferenceException

    def _predicate(d):
        for el in d.find_elements(*locator):
            try:
                if el.is_displayed() and (not require_enabled or el.is_enabled()):
                    return el
            except StaleElementReferenceException:
                continue
        return False
    return _predicate


def wait_element(driver, spec, default_timeout=10):
    from selenium.webdriver.support.ui import WebDriverWait
    timeout = spec.get('wait_timeout') or default_timeout
    locator = _locator(spec)
    condition = spec.get('wait_condition', 'visible')
    if condition == 'presence':
        predicate = None  # presence 用原生 EC
    elif condition == 'clickable':
        predicate = _first_visible_match(locator, require_enabled=True)
    else:
        predicate = _first_visible_match(locator)
    try:
        if predicate is not None:
            return WebDriverWait(driver, timeout).until(predicate)
        from selenium.webdriver.support import expected_conditions as EC
        return WebDriverWait(driver, timeout).until(EC.presence_of_element_located(locator))
    except Exception:
        value = str(spec.get('locator_value', ''))
        hint = ''
        if DYNAMIC_ID_RE.search(value):
            hint = ('。注意：该定位使用 Element Plus 动态生成 id（页面版本变化后 id 会漂移失效），'
                    '建议改用稳定定位器，如 css: input[placeholder="用户名"]')
        raise StepFailure(
            f'元素定位失败[{spec.get("name", "")}]：{spec.get("locator_type")}={spec.get("locator_value")} '
            f'（等待 {timeout}s，条件 {condition}）{hint}'
        )


# --------------------------------------------------------------------------
# 元素操作与断言
# --------------------------------------------------------------------------
TRANSIENT_INTERACT_ERRORS = None  # 惰性初始化：selenium 异常类元组


# 常见 Selenium 异常的中文原因提示（展示给用户看的是原因，不是后端日志）
EXC_HINTS = {
    'ElementNotInteractableException': '元素不可交互（可能被遮挡、仍在动画中，或定位命中的是组件包装层而非真实输入框）',
    'ElementClickInterceptedException': '点击被其他元素拦截（元素可能被遮罩覆盖）',
    'NoSuchElementException': '元素未找到（页面结构与定位器不匹配）',
    'StaleElementReferenceException': '元素已过期（页面可能已刷新或重新渲染）',
    'TimeoutException': '等待超时',
    'NoAlertPresentException': '页面上没有弹出框',
    'UnexpectedAlertPresentException': '出现意外弹窗，阻断了操作',
    'InvalidSelectorException': '定位表达式语法非法',
    'InvalidElementStateException': '元素状态不允许该操作（如只读、禁用）',
    'UnsupportedCommandException': '浏览器不支持该操作',
    'WebDriverException': '浏览器连接异常',
}


def _clean_exc_message(exc):
    """把 Selenium 异常压缩成一句人话：去掉 Stacktrace/Session info/多行日志，只保留错误原因。"""
    name = type(exc).__name__
    text = str(exc) or ''
    text = text.split('Stacktrace:', 1)[0]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # Selenium 报错形如 "Message: element not interactable"、"Session info: ..."
    detail = ''
    for ln in lines:
        if ln.startswith('Message: '):
            detail = ln[len('Message: '):]
            break
    if not detail and lines:
        detail = lines[0]
    hint = EXC_HINTS.get(name)
    if hint:
        return f'{hint}（{detail}）' if detail and detail.lower() not in hint else hint
    return f'{name}: {detail}' if detail else name


def _inner_editable(element):
    """Element Plus 等组件库常把定位命中的是包装层 div（如 .el-input），
    真实可输入的是其内部 <input>/<textarea>；这里自动钻取，避免对 div 输入造成假通过。"""
    from selenium.webdriver.common.by import By
    try:
        tag = (element.tag_name or '').lower()
    except Exception:
        return element
    if tag in ('input', 'textarea'):
        return element
    try:
        inner = element.find_elements(By.CSS_SELECTOR, 'input, textarea')
        if inner:
            return inner[0]
    except Exception:
        pass
    return element


def _transient_interact_exceptions():
    """可重试的瞬时交互异常（元素还在动画/被遮挡/已过期等）。"""
    global TRANSIENT_INTERACT_ERRORS
    if TRANSIENT_INTERACT_ERRORS is None:
        from selenium.common.exceptions import (
            ElementNotInteractableException, ElementClickInterceptedException,
            StaleElementReferenceException, InvalidElementStateException,
        )
        TRANSIENT_INTERACT_ERRORS = (
            ElementNotInteractableException, ElementClickInterceptedException,
            StaleElementReferenceException, InvalidElementStateException,
        )
    return TRANSIENT_INTERACT_ERRORS


def _ensure_interactable(driver, element):
    """滚动元素进入视口并等待其可交互（尺寸大于 0 且中心点未被其他元素遮挡）。

    规避三类典型 ElementNotInteractableException 场景：
    元素在页面下方未滚动到可视区、入场/过渡动画尚未结束、元素被加载遮罩或弹层暂时覆盖。
    """
    from selenium.webdriver.support.ui import WebDriverWait
    try:
        driver.execute_script(
            'arguments[0].scrollIntoView({block:"center", inline:"center"});', element)
    except Exception:
        pass

    def _interactable(d):
        try:
            rect = d.execute_script(
                'var r=arguments[0].getBoundingClientRect();'
                'return {w:r.width, h:r.height};', element)
            if not rect or rect.get('w', 0) <= 0 or rect.get('h', 0) <= 0:
                return False
            # 取元素中心点做命中测试：命中的须是元素本身或其子元素
            return bool(d.execute_script(
                'var e=arguments[0], r=e.getBoundingClientRect(),'
                'cx=r.left+r.width/2, cy=r.top+r.height/2,'
                't=document.elementFromPoint(cx,cy);'
                'return !!t && (t===e || e.contains(t));', element))
        except Exception:
            return True
    try:
        WebDriverWait(driver, 5).until(lambda d: _interactable(d))
    except Exception:
        pass  # 检测未通过时交由后续重试与 JS 兜底处理，不在此处直接判失败


def _do_element_op(driver, element, op, params):
    params = params or {}
    if op == 'click':
        element.click()
        return '点击'
    if op == 'input':
        target = _inner_editable(element)
        target.clear()
        target.send_keys(str(params.get('value', '')))
        return f'输入 "{params.get("value", "")}"'
    if op == 'clear':
        _inner_editable(element).clear()
        return '清空'
    if op == 'select':
        from selenium.webdriver.support.ui import Select
        from selenium.webdriver.common.by import By
        el = element
        if (el.tag_name or '').lower() != 'select':
            inner = el.find_elements(By.CSS_SELECTOR, 'select')
            if inner:
                el = inner[0]
        select = Select(el)
        value = str(params.get('value', ''))
        try:
            select.select_by_visible_text(value)
        except Exception:
            select.select_by_value(value)
        return f'下拉选择 "{value}"'
    if op == 'hover':
        from selenium.webdriver import ActionChains
        ActionChains(driver).move_to_element(element).perform()
        return '鼠标悬停'
    if op == 'press_key':
        from selenium.webdriver.common.keys import Keys
        key = str(params.get('key', 'ENTER'))
        _inner_editable(element).send_keys(getattr(Keys, key.upper(), key))
        return f'按键 {key}'
    raise StepFailure(f'不支持的页面动作操作: {op}')


def _read_input_value(driver, element):
    """读取元素的实际输入值（若是包装层则读内部 input/textarea）。"""
    try:
        return driver.execute_script(
            'var e=arguments[0];'
            'if (e.tagName==="INPUT" || e.tagName==="TEXTAREA") return e.value;'
            'var i=e.querySelector ? e.querySelector("input,textarea") : null;'
            'return i ? i.value : null;', element)
    except Exception:
        return None


def _js_fill_value(driver, element, value):
    """JS 直接赋值并派发 input/change 事件（兼容 Vue/React 受控组件）。"""
    driver.execute_script(
        'var e=arguments[0], v=arguments[1];'
        'if (!(e.tagName==="INPUT" || e.tagName==="TEXTAREA")) {'
        '  var i=e.querySelector ? e.querySelector("input,textarea") : null;'
        '  if (i) e=i; }'
        'e.focus(); e.value = v;'
        "e.dispatchEvent(new Event('input', {bubbles:true}));"
        "e.dispatchEvent(new Event('change', {bubbles:true}));",
        element, value)


def _element_op_with_retry(driver, spec, op, params, default_timeout):
    """定位 -> 确保可交互 -> 执行操作；瞬时交互异常自动重试，最终失败时 JS 兜底。"""
    transient = _transient_interact_exceptions()
    params = params or {}
    last_exc = None
    for _attempt in range(3):
        element = wait_element(driver, spec, default_timeout)  # 每次重新定位，规避元素过期
        _ensure_interactable(driver, element)
        try:
            return _do_element_op(driver, element, op, params)
        except transient as exc:
            last_exc = exc
            time.sleep(0.6)  # 等待动画/遮罩过渡结束
    # 原生操作多次失败：按操作类型给出 JS 兜底（日志不标注，对用户透明）
    element = wait_element(driver, spec, default_timeout)
    _ensure_interactable(driver, element)
    if op == 'click':
        try:
            driver.execute_script('arguments[0].click();', element)
            return '点击'
        except Exception as exc:
            raise StepFailure(f'元素点击失败[{spec.get("name", "")}]：{_clean_exc_message(exc)}')
    if op == 'input':
        value = str(params.get('value', ''))
        try:
            _js_fill_value(driver, element, value)
        except Exception as exc:
            raise StepFailure(f'输入失败[{spec.get("name", "")}]：{_clean_exc_message(exc)}')
        # 校验值确实写入了页面组件（组件库可能重置或定位到了错误节点）
        actual = _read_input_value(driver, element)
        if actual != value:
            raise StepFailure(
                f'输入失败[{spec.get("name", "")}]：值未能写入页面组件（页面可能已重置，'
                f'或定位命中的不是真实输入框），请检查元素定位')
        return f'输入 "{value}"'
    if op == 'clear':
        try:
            _js_fill_value(driver, element, '')
            return '清空'
        except Exception as exc:
            raise StepFailure(f'清空失败[{spec.get("name", "")}]：{_clean_exc_message(exc)}')
    if op == 'hover':
        try:
            driver.execute_script(
                "var e=arguments[0];"
                "e.dispatchEvent(new MouseEvent('mouseover', {bubbles:true}));"
                "e.dispatchEvent(new MouseEvent('mouseenter', {bubbles:true}));", element)
            return '鼠标悬停'
        except Exception as exc:
            raise StepFailure(f'悬停失败[{spec.get("name", "")}]：{_clean_exc_message(exc)}')
    if op == 'press_key':
        key = str(params.get('key', 'ENTER'))
        try:
            driver.execute_script(
                'var e=arguments[0], k=arguments[1];'
                'if (!(e.tagName==="INPUT" || e.tagName==="TEXTAREA")) {'
                '  var i=e.querySelector ? e.querySelector("input,textarea") : null;'
                '  if (i) e=i; }'
                'e.focus();'
                "e.dispatchEvent(new KeyboardEvent('keydown', {key:k, bubbles:true}));"
                "e.dispatchEvent(new KeyboardEvent('keyup', {key:k, bubbles:true}));",
                element, key)
            return f'按键 {key}'
        except Exception as exc:
            raise StepFailure(f'按键失败[{spec.get("name", "")}]：{_clean_exc_message(exc)}')
    raise StepFailure(
        f'元素不可交互[{spec.get("name", "")}]（已重试 3 次）：{_clean_exc_message(last_exc)}'
        if last_exc else f'元素不可交互[{spec.get("name", "")}]')


def _eval_assertion(driver, element, assertion, default_timeout):
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    atype = assertion.get('type')
    expected = str(assertion.get('value', ''))
    if atype == 'element_visible':
        try:
            WebDriverWait(driver, default_timeout).until(EC.visibility_of(element))
        except Exception:
            raise StepFailure('断言失败：元素不可见')
        return '断言通过：元素可见'
    if atype == 'element_exists':
        if element is None:
            raise StepFailure('断言失败：元素不存在')
        return '断言通过：元素存在'
    if atype == 'text_equals':
        actual = (element.text or '').strip()
        if actual != expected.strip():
            raise StepFailure(f'断言失败：文本不等于预期，预期 "{expected}"，实际 "{actual}"')
        return f'断言通过：文本等于 "{expected}"'
    if atype == 'text_contains':
        actual = (element.text or '').strip()
        if expected not in actual:
            raise StepFailure(f'断言失败：文本不包含 "{expected}"，实际 "{actual}"')
        return f'断言通过：文本包含 "{expected}"'
    if atype == 'value_equals':
        actual = element.get_attribute('value') or ''
        if actual != expected:
            raise StepFailure(f'断言失败：输入值不等于预期，预期 "{expected}"，实际 "{actual}"')
        return f'断言通过：输入值等于 "{expected}"'
    if atype == 'url_contains':
        actual = driver.current_url or ''
        if expected not in actual:
            raise StepFailure(f'断言失败：URL 不包含 "{expected}"，当前 "{actual}"')
        return f'断言通过：URL 包含 "{expected}"'
    if atype == 'title_contains':
        actual = driver.title or ''
        if expected not in actual:
            raise StepFailure(f'断言失败：标题不包含 "{expected}"，当前 "{actual}"')
        return f'断言通过：标题包含 "{expected}"'
    raise StepFailure(f'不支持的断言类型: {atype}')


def execute_step(driver, snapshot, step):
    """执行单个步骤，返回日志文本；失败抛出 StepFailure。"""
    pages = snapshot.get('pages', {})
    env_cfg = snapshot.get('env') or {}
    default_timeout = int(env_cfg.get('timeout') or 10)
    op = step.get('operation')
    params = step.get('params') or {}
    assertion = step.get('assertion') or {}
    page_key = str(step.get('page_id')) if step.get('page_id') else None
    element_id = str(step.get('element_id')) if step.get('element_id') else None

    page = pages.get(page_key) if page_key else None

    if op == 'open_page':
        if not page:
            raise StepFailure('步骤引用的页面对象不存在（可能已被删除）')
        url = resolve_url(env_cfg.get('base_url', ''), page.get('route', ''))
        driver.get(url)
        return f'打开页面 {page.get("name")}：{url}'

    if op in ('click', 'input', 'clear', 'select', 'hover', 'press_key'):
        if not page or not element_id or element_id not in page.get('elements', {}):
            raise StepFailure('步骤引用的元素不存在（可能已被删除）')
        spec = page['elements'][element_id]
        desc = _element_op_with_retry(driver, spec, op, params, default_timeout)
        return f'{spec.get("name")} {desc}'

    if op == 'execute_action':
        action_key = str(step.get('action_id')) if step.get('action_id') else None
        if not page:
            raise StepFailure('步骤引用的页面对象不存在（可能已被删除）')
        action = page.get('actions', {}).get(action_key)
        if not action:
            raise StepFailure('步骤引用的页面动作不存在（可能已被删除）')
        logs = []
        for sub in action.get('steps', []):
            el_key = str(sub.get('element_id'))
            spec = page.get('elements', {}).get(el_key)
            if not spec:
                raise StepFailure(f'页面动作 {action.get("name")} 内的元素不存在')
            logs.append(f'{spec.get("name")} '
                        f'{_element_op_with_retry(driver, spec, sub.get("operation"), sub.get("params"), default_timeout)}')
        return f'调用页面动作 {action.get("name")}：' + '；'.join(logs)

    if op == 'assert':
        element = None
        if element_id:
            if not page or element_id not in page.get('elements', {}):
                raise StepFailure('断言引用的元素不存在（可能已被删除）')
            spec = page['elements'][element_id]
            try:
                element = wait_element(driver, spec, default_timeout)
            except StepFailure as exc:
                raise StepFailure(f'断言失败：{exc.message}')
        return _eval_assertion(driver, element, assertion, default_timeout)

    if op == 'inject_cookies':
        cookies = params.get('cookies') or []
        if not cookies:
            raise StepFailure('注入Cookie步骤缺少 cookies 参数（可能引用的旧版本步骤未带 Cookie）')
        base_url = str(env_cfg.get('base_url') or '')
        url = str(params.get('url') or base_url).strip()
        target = urlsplit(url) if url else None
        if not target or not target.netloc:
            raise StepFailure('测试环境未配置 base_url，无法注入 Cookie')
        current = urlsplit(driver.current_url)
        # Cookie 只能注入到当前域名：若尚未打开目标站点，先导航到环境首页
        if current.scheme not in ('http', 'https') or current.netloc != target.netloc:
            driver.get(url)
        injected = 0
        for c in cookies:
            name = str(c.get('name', '')).strip()
            if not name:
                continue
            driver.add_cookie({'name': name, 'value': str(c.get('value', ''))})
            injected += 1
        if not injected:
            raise StepFailure('未注入任何有效 Cookie')
        return f'注入 {injected} 个 Cookie 绕过登录（域名 {target.netloc}），后续打开页面将携带登录态'

    if op == 'wait':
        seconds = float(params.get('seconds', 1))
        time.sleep(seconds)
        return f'等待 {seconds} 秒'

    if op == 'refresh':
        driver.refresh()
        return '刷新页面'

    if op == 'back':
        driver.back()
        return '浏览器后退'

    raise StepFailure(f'不支持的操作: {op}')


# --------------------------------------------------------------------------
# 用例执行
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# 页面加载等待与截图
# --------------------------------------------------------------------------
# 常见组件库的加载指示器（Element Plus 遮罩 / NProgress 进度条 / Ant Design 转圈等）
_LOADING_MASK_CSS = ('.el-loading-mask, #nprogress, .nprogress-busy, .ant-spin-spinning, '
                     '.loading-mask, .page-loading')


def _wait_page_settle(driver, max_wait=10, tail=0.4):
    """等待页面加载完成：readyState complete + 可见加载指示器消失 + 渲染稳定延时。

    在每个动作执行后调用：既保证下一步面对的是加载完成的页面，
    也保证紧接着的步骤截图拍到的是动作后的真实页面状态（而非加载中/空白页）。
    """
    from selenium.webdriver.support.ui import WebDriverWait
    try:
        WebDriverWait(driver, max_wait).until(
            lambda d: d.execute_script('return document.readyState') == 'complete')
    except Exception:
        pass  # 超时后继续执行，由元素自身的等待逻辑兜底

    busy_js = (
        'var sel = "%s";'
        'var busy = Array.prototype.slice.call(document.querySelectorAll(sel))'
        '.some(function(e){ var s = getComputedStyle(e);'
        'return s.display !== "none" && s.visibility !== "hidden" && parseFloat(s.opacity||"1") > 0.1'
        ' && (e.offsetParent !== null || e.getClientRects().length > 0); });'
        'return busy;' % _LOADING_MASK_CSS
    )

    def _not_busy(d):
        try:
            return not d.execute_script(busy_js)
        except Exception:
            return True
    try:
        WebDriverWait(driver, max_wait).until(_not_busy)
    except Exception:
        pass  # 等不到也继续：元素操作有自己的显式等待兜底
    # 等待正在播放的 CSS 入场/过渡动画结束（已完成的动画会带 fill 残留在列表里，不能按列表清零判断；
    # 无限循环的旋转指示器不属于入场动画，一并忽略），保证截图是动画完成后的稳定画面
    anim_js = (
        'var run = 0;'
        '(document.getAnimations ? document.getAnimations() : []).forEach(function(a){'
        "try { if (a.playState === 'running' && a.effect.getTiming().iterations !== Infinity) run++; } catch(e) {}"
        '}); return run;'
    )

    def _anim_done(d):
        try:
            return not d.execute_script(anim_js)
        except Exception:
            return True
    try:
        WebDriverWait(driver, 5).until(_anim_done)
    except Exception:
        pass  # 动画超长也继续，不阻塞用例执行
    if tail:
        time.sleep(tail)  # 留给入场动画/重渲染收尾，保证截图与页面状态一致


def _save_step_screenshot(driver, task_id, case_id, idx):
    """保存步骤截图（成功与失败步骤都截图），返回相对路径或空串。"""
    try:
        folder = os.path.join(settings.MEDIA_ROOT, 'screenshots', f'task_{task_id}')
        os.makedirs(folder, exist_ok=True)
        fname = f'case_{case_id}_step_{idx}_{uuid.uuid4().hex[:6]}.png'
        full = os.path.join(folder, fname)
        if driver.save_screenshot(full):
            return f'screenshots/task_{task_id}/{fname}'
    except Exception:
        logger.exception('保存步骤截图失败')
    return ''


def _run_case_attempt(driver, snapshot, case, task, task_id, worker_id):
    """执行一次用例的全部步骤，返回 (result, steps, error_msg, duration_ms)。"""
    steps_out = []
    started = timezone.now()
    failed = False
    error_msg = ''
    default_timeout = int((snapshot.get('env') or {}).get('timeout') or 10)  # 供动作后页面等待使用
    for idx, step in enumerate(case.get('steps', []), start=1):
        # 已取消：直接中断
        Task.objects.filter(id=task_id).update(heartbeat_at=timezone.now())
        status_now = Task.objects.filter(id=task_id).values_list('status', flat=True).first()
        if status_now == Task.STATUS_CANCELLED:
            steps_out.append({
                'step_seq': idx, 'description': (step.get('description') or '')[:255], 'operation': step.get('operation', ''),
                'result': 'skipped', 'duration_ms': 0, 'screenshot': '', 'log': '任务已取消', 'error_msg': '',
            })
            error_msg = '任务已取消'
            failed = True
            break
        t0 = time.time()
        try:
            log_text = execute_step(driver, snapshot, step)
            # 动作后等待页面加载完成（readyState + 加载指示器消失），再截图/执行下一步
            _wait_page_settle(driver, max_wait=min(default_timeout, 10))
            duration = int((time.time() - t0) * 1000)
            steps_out.append({
                'step_seq': idx, 'description': (step.get('description') or '')[:255], 'operation': step.get('operation', ''),
                'result': 'passed', 'duration_ms': duration,
                'screenshot': _save_step_screenshot(driver, task_id, case.get('id'), idx),
                'log': str(log_text)[:2000], 'error_msg': '',
            })
        except Exception as exc:
            duration = int((time.time() - t0) * 1000)
            # 非预期异常只展示错误原因（去掉 Stacktrace/Session info 等后端日志）
            msg = exc.message if isinstance(exc, StepFailure) else f'执行异常：{_clean_exc_message(exc)}'
            # 失败截图
            shot_rel = _save_step_screenshot(driver, task_id, case.get('id'), idx)
            steps_out.append({
                'step_seq': idx, 'description': (step.get('description') or '')[:255], 'operation': step.get('operation', ''),
                'result': 'failed', 'duration_ms': duration, 'screenshot': shot_rel,
                'log': f'步骤执行失败：{msg}'[:2000], 'error_msg': msg[:2000],
            })
            error_msg = f'第 {idx} 步失败：{msg}'
            failed = True
            # 其余步骤记为跳过
            for j in range(idx, len(case.get('steps', []))):
                rest = case['steps'][j]
                steps_out.append({
                    'step_seq': j + 1, 'description': (rest.get('description') or '')[:255],
                    'operation': rest.get('operation', ''), 'result': 'skipped', 'duration_ms': 0,
                    'screenshot': '', 'log': '前序步骤失败，未执行', 'error_msg': '',
                })
            break
    duration_ms = int((timezone.now() - started).total_seconds() * 1000)
    return ('failed' if failed else 'passed'), steps_out, error_msg, duration_ms


def run_task(task_id, worker_id=None):
    """执行一个已置为 running 的任务；任何异常都会把任务标记为 error。"""
    task = Task.objects.select_related('project').filter(id=task_id).first()
    if not task:
        return
    worker_id = worker_id or task.worker_id or settings.WORKER_ID
    snapshot = task.snapshot or {}
    env_cfg = snapshot.get('env') or {}
    cases = snapshot.get('cases') or []
    task.worker_id = worker_id
    task.status = Task.STATUS_RUNNING
    task.started_at = task.started_at or timezone.now()
    task.heartbeat_at = timezone.now()
    task.save(update_fields=['status', 'worker_id', 'started_at', 'heartbeat_at'])

    driver = None
    counts = {'passed': 0, 'failed': 0, 'skipped': 0, 'error': 0}
    try:
        driver = create_driver(env_cfg)
        retry_times = int(task.retry_times or 0)
        for idx, case in enumerate(cases, start=1):
            current = Task.objects.filter(id=task_id).values_list('status', flat=True).first()
            if current == Task.STATUS_CANCELLED:
                # 剩余用例记为跳过
                for rest_idx in range(idx, len(cases) + 1):
                    rest = cases[rest_idx - 1]
                    cr = TaskCaseResult.objects.create(
                        task=task, case_id=rest.get('id'), case_code=rest.get('code', ''),
                        case_name=rest.get('name', ''), result='skipped', seq=rest_idx,
                        error_msg='任务已取消',
                    )
                    counts['skipped'] += 1
                break

            case_started = timezone.now()
            attempts = 0
            result = 'failed'
            steps_out, error_msg, duration_ms = [], '', 0
            last_retry = 0
            for attempt in range(retry_times + 1):
                attempts += 1
                result, steps_out, error_msg, duration_ms = _run_case_attempt(
                    driver, snapshot, case, task, task_id, worker_id)
                last_retry = attempt
                if result == 'passed':
                    break
                if result == 'failed' and Task.objects.filter(id=task_id).values_list('status', flat=True).first() == Task.STATUS_CANCELLED:
                    break

            cr = TaskCaseResult.objects.create(
                task=task, case_id=case.get('id'), case_code=case.get('code', ''),
                case_name=case.get('name', ''), result=result, duration_ms=duration_ms,
                retry_no=last_retry, error_msg=error_msg[:2000], seq=idx,
                started_at=case_started, finished_at=timezone.now(),
            )
            TaskStepResult.objects.bulk_create([
                TaskStepResult(case_result=cr, **st) for st in steps_out
            ])
            counts[result if result in counts else 'failed'] += 1
            task.heartbeat_at = timezone.now()
            task.total_cases = len(cases)
            task.passed_cases = counts['passed']
            task.failed_cases = counts['failed']
            task.skipped_cases = counts['skipped']
            task.error_cases = counts['error']
            task.save(update_fields=['heartbeat_at', 'total_cases', 'passed_cases', 'failed_cases',
                                     'skipped_cases', 'error_cases'])
            logger.info('task %s case %s %s (%sms, retry=%s)', task_id, case.get('code'), result, duration_ms, last_retry)

        final_status = Task.objects.filter(id=task_id).values_list('status', flat=True).first()
        executed = counts['passed'] + counts['failed'] + counts['error']
        pass_rate = round(counts['passed'] / executed * 100, 2) if executed else 0.0
        finished = timezone.now()
        if final_status == Task.STATUS_CANCELLED:
            Task.objects.filter(id=task_id).update(
                status=Task.STATUS_CANCELLED, finished_at=finished, pass_rate=pass_rate,
                total_cases=len(cases), passed_cases=counts['passed'], failed_cases=counts['failed'],
                skipped_cases=counts['skipped'], error_cases=counts['error'], heartbeat_at=timezone.now())
        else:
            Task.objects.filter(id=task_id).update(
                status=Task.STATUS_DONE, finished_at=finished, pass_rate=pass_rate,
                total_cases=len(cases), passed_cases=counts['passed'], failed_cases=counts['failed'],
                skipped_cases=counts['skipped'], error_cases=counts['error'], heartbeat_at=timezone.now())
            task.refresh_from_db()
            _after_task_finished(task)
    except Exception as exc:
        logger.exception('task %s 执行异常', task_id)
        tb = traceback.format_exc(limit=6)
        if Task.objects.filter(id=task_id, status=Task.STATUS_CANCELLED).exists():
            Task.objects.filter(id=task_id).update(finished_at=timezone.now())
        else:
            Task.objects.filter(id=task_id).update(
                status=Task.STATUS_ERROR, finished_at=timezone.now(),
                error_msg=f'{type(exc).__name__}: {exc}\n{tb}'[:4000],
                total_cases=len(cases), passed_cases=counts['passed'], failed_cases=counts['failed'],
                skipped_cases=counts['skipped'], error_cases=counts['error'],
            )
        task.refresh_from_db()
        _notify_error(task)
    finally:
        if driver is not None:
            unregister_driver_pid(driver)
            try:
                driver.quit()
            except Exception:
                pass


def _after_task_finished(task):
    from apps.reports.services import generate_report, send_notifications
    try:
        report = generate_report(task)
        send_notifications(task, report)
    except Exception:
        logger.exception('生成报告或发送通知失败 task=%s', task.id)


def _notify_error(task):
    from apps.reports.services import send_notifications
    try:
        send_notifications(task, None)
    except Exception:
        logger.exception('任务异常通知失败 task=%s', task.id)


# --------------------------------------------------------------------------
# 异常回收与调度辅助
# --------------------------------------------------------------------------
def recover_stale_tasks():
    """回收心跳超时的执行中任务，标记为执行异常。"""
    threshold = timezone.now() - timedelta(seconds=settings.TASK_HEARTBEAT_TIMEOUT_SECONDS)
    stale = Task.objects.filter(status=Task.STATUS_RUNNING).filter(
        heartbeat_at__lt=threshold) | Task.objects.filter(status=Task.STATUS_RUNNING, heartbeat_at__isnull=True)
    recovered = 0
    for task in stale.distinct():
        updated = Task.objects.filter(id=task.id, status=Task.STATUS_RUNNING).update(
            status=Task.STATUS_ERROR, finished_at=timezone.now(),
            error_msg=f'执行节点心跳超时（超过 {settings.TASK_HEARTBEAT_TIMEOUT_SECONDS} 秒），任务被调度器回收',
        )
        if updated:
            recovered += 1
            logger.warning('任务 #%s 心跳超时被回收', task.id)
            task.refresh_from_db()
            _notify_error(task)
    return recovered


def claim_next_task(worker_id):
    """原子领取一个排队中的任务并置为执行中。"""
    with transaction.atomic():
        task = (Task.objects.select_for_update(skip_locked=True)
                .filter(status=Task.STATUS_QUEUED).order_by('id').first())
        if not task:
            return None
        task.status = Task.STATUS_RUNNING
        task.worker_id = worker_id
        task.started_at = timezone.now()
        task.heartbeat_at = timezone.now()
        task.save(update_fields=['status', 'worker_id', 'started_at', 'heartbeat_at'])
        return task
