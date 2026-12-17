"""元素在线探测：在真实浏览器中打开页面并逐一尝试定位元素。"""
import logging

from apps.tasks.engine import StepFailure, create_driver, resolve_url, wait_element

logger = logging.getLogger('engine')


def probe_page_elements(page, env, element_ids=None):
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
