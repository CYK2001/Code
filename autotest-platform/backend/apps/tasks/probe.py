"""元素在线探测：在真实浏览器中打开页面并逐一尝试定位元素。"""
import logging

from apps.common.exceptions import BusinessError
from apps.tasks.engine import StepFailure, create_driver, resolve_url, wait_element

logger = logging.getLogger('engine')


def parse_cookie_str(raw):
    """解析 'name=value; name2=value2' 格式的 Cookie 字符串为 [{name, value}]。"""
    if not raw or not str(raw).strip():
        return []
    cookies = []
    for chunk in str(raw).split(';'):
        chunk = chunk.strip()
        if not chunk:
            continue
        if '=' not in chunk:
            raise BusinessError(f'Cookie 格式不正确：{chunk}（须为 name=value，多对以分号分隔）')
        name, _, value = chunk.partition('=')
        name = name.strip()
        if name:
            cookies.append({'name': name, 'value': value.strip()})
    return cookies


def probe_page_elements(page, env, element_ids=None, cookies=None):
    elements = list(page.elements.all().order_by('seq', 'id'))
    if element_ids:
        id_set = {str(x) for x in element_ids}
        elements = [e for e in elements if str(e.id) in id_set]

    env_cfg = {'browser': env.browser, 'headless': env.headless, 'timeout': env.timeout}
    driver = create_driver(env_cfg)
    results = []
    try:
        url = resolve_url(env.base_url, page.route)
        try:
            # 传入登录 Cookie 时先注入再打开目标页（Cookie 只能注入到 base_url 域名下）
            inject = [c for c in (cookies or []) if str(c.get('name', '') or '').strip()]
            if inject and env.base_url:
                driver.get(env.base_url)
                for c in inject:
                    driver.add_cookie({'name': str(c['name']).strip(),
                                       'value': str(c.get('value', '') or '')})
            driver.get(url)
        except Exception as exc:
            return [{'element_id': e.id, 'name': e.name, 'found': False,
                     'message': f'打开页面失败：{exc}'} for e in elements]

        for e in elements:
            spec = {
                'name': e.name, 'locator_type': e.locator_type, 'locator_value': e.locator_value,
                'wait_condition': e.wait_condition,
                'wait_timeout': min(e.wait_timeout or env.timeout, max(1, env.timeout)),
            }
            try:
                el = wait_element(driver, spec, env.timeout)
                text = ''
                try:
                    text = (el.text or '').strip()[:100]
                except Exception:
                    pass
                results.append({
                    'element_id': e.id, 'name': e.name, 'locator_type': e.locator_type,
                    'locator_value': e.locator_value, 'found': True,
                    'message': '定位成功', 'tag': getattr(el, 'tag_name', ''),
                    'displayed': bool(el.is_displayed()), 'text': text,
                })
            except StepFailure as exc:
                results.append({
                    'element_id': e.id, 'name': e.name, 'locator_type': e.locator_type,
                    'locator_value': e.locator_value, 'found': False, 'message': exc.message,
                })
            except Exception as exc:
                results.append({
                    'element_id': e.id, 'name': e.name, 'locator_type': e.locator_type,
                    'locator_value': e.locator_value, 'found': False,
                    'message': f'{type(exc).__name__}: {exc}',
                })
    finally:
        try:
            driver.quit()
        except Exception:
            pass
    return results
