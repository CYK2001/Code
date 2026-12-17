"""页面对象版本快照、代码导出、版本对比。"""
from apps.projects.models import PomPageVersion


def build_page_snapshot(page):
    elements = list(page.elements.all().order_by('seq', 'id'))
    actions = list(page.actions.all().order_by('seq', 'id'))
    return {
        'page': {
            'name': page.name, 'class_name': page.class_name, 'module': page.module,
            'route': page.route, 'description': page.description, 'status': page.status,
            'version': page.version,
        },
        'elements': [{
            'name': e.name, 'locator_type': e.locator_type, 'locator_value': e.locator_value,
            'wait_condition': e.wait_condition, 'wait_timeout': e.wait_timeout,
            'description': e.description, 'seq': e.seq,
        } for e in elements],
        'actions': [{
            'name': a.name, 'description': a.description, 'seq': a.seq,
            'steps': [{
                'element_name': s.element.name if s.element else '',
                'operation': s.operation, 'params': s.params or {},
                'description': s.description, 'seq': s.seq,
            } for s in a.steps.all().order_by('seq', 'id')],
        } for a in actions],
    }


def take_page_snapshot(page, user=None, summary=''):
    """保存一次版本快照：版本号自增 +1，写入 pom_page_version。"""
    page.version = (page.version or 0) + 1
    page.save(update_fields=['version', 'updated_at'])
    snapshot = build_page_snapshot(page)
    snapshot['page']['version'] = page.version
    return PomPageVersion.objects.create(
        page=page, version=page.version, snapshot=snapshot,
        summary=summary[:255] or f'版本 {page.version}', created_by=user,
    )


def compare_snapshots(snap_a, snap_b):
    """对比两个快照（a 为基准，b 为对比版本）。"""
    ea = {e['name']: e for e in snap_a.get('elements', [])}
    aa = {a['name']: a for a in snap_a.get('actions', [])}
    eb = {e['name']: e for e in snap_b.get('elements', [])}
    ab = {a['name']: a for a in snap_b.get('actions', [])}
    result = {'page_changed': [], 'elements': {'added': [], 'removed': [], 'changed': []},
              'actions': {'added': [], 'removed': [], 'changed': []}}
    pa, pb = snap_a.get('page', {}), snap_b.get('page', {})
    for field in ('name', 'class_name', 'module', 'route', 'description', 'status'):
        if pa.get(field) != pb.get(field):
            result['page_changed'].append({'field': field, 'from': pa.get(field), 'to': pb.get(field)})
    for name in eb:
        if name not in ea:
            result['elements']['added'].append(name)
        elif ea[name] != eb[name]:
            changed_fields = [k for k in ea[name] if ea[name].get(k) != eb[name].get(k)]
            result['elements']['changed'].append({'name': name, 'fields': changed_fields})
    for name in ea:
        if name not in eb:
            result['elements']['removed'].append(name)
    for name in ab:
        if name not in aa:
            result['actions']['added'].append(name)
        elif aa[name] != ab[name]:
            result['actions']['changed'].append(name)
    for name in aa:
        if name not in ab:
            result['actions']['removed'].append(name)
    return result


BY_MAP = {
    'id': 'By.ID', 'css': 'By.CSS_SELECTOR', 'xpath': 'By.XPATH', 'name': 'By.NAME',
    'class_name': 'By.CLASS_NAME', 'tag_name': 'By.TAG_NAME',
    'link_text': 'By.LINK_TEXT', 'partial_link_text': 'By.PARTIAL_LINK_TEXT',
}


def export_page_code(page):
    """导出 Python + Selenium 4 风格的 Page Object 类代码。"""
    elements = list(page.elements.all().order_by('seq', 'id'))
    actions = list(page.actions.all().order_by('seq', 'id'))
    lines = [
        '# -*- coding: utf-8 -*-',
        f'"""页面对象：{page.name}（{page.route}）—— 由自动化测试平台导出生成"""',
        'from selenium.webdriver.common.by import By',
        'from selenium.webdriver.support.ui import WebDriverWait, Select',
        'from selenium.webdriver.support import expected_conditions as EC',
        '',
        '',
        f'class {page.class_name}:',
        f'    """{page.name}"""',
        '',
        f'    ROUTE = {page.route!r}',
        '',
        '    # 元素定位器：(By 定位方式, 定位表达式, 等待条件, 等待超时秒)',
    ]
    if not elements:
        lines.append('    pass')
    for e in elements:
        lines.append(
            f'    {e.name.upper()} = ({BY_MAP.get(e.locator_type, "By.CSS_SELECTOR")}, '
            f'{e.locator_value!r}, {e.wait_condition!r}, {e.wait_timeout})'
        )
    lines += [
        '',
        '    def __init__(self, driver, base_url="", default_timeout=10):',
        '        self.driver = driver',
        '        self.base_url = base_url.rstrip("/")',
        '        self.default_timeout = default_timeout',
        '',
        '    def open(self):',
        '        url = self.ROUTE if self.ROUTE.startswith("http") else self.base_url + "/" + self.ROUTE.lstrip("/")',
        '        self.driver.get(url)',
        '        return self',
        '',
        '    def _find(self, name):',
        '        by, value, condition, timeout = getattr(self, name.upper())',
        '        if condition == "presence":',
        '            cond = EC.presence_of_element_located((by, value))',
        '        elif condition == "clickable":',
        '            cond = EC.element_to_be_clickable((by, value))',
        '        else:',
        '            cond = EC.visibility_of_element_located((by, value))',
        '        return WebDriverWait(self.driver, timeout).until(cond)',
        '',
    ]
    if actions:
        lines.append('    # ---- 页面动作 ----')
    for a in actions:
        method = ''.join(ch if (ch.isalnum() or ch == '_') else '_' for ch in a.name)
        if not method or method[0].isdigit():
            method = 'action_' + method
        lines += ['', f'    def {method}(self):', f'        """{a.description or a.name}"""']
        steps = list(a.steps.all().order_by('seq', 'id'))
        if not steps:
            lines.append('        pass')
        for s in steps:
            if not s.element:
                continue
            name = s.element.name
            p = s.params or {}
            op = s.operation
            if op == 'click':
                lines.append(f'        self._find({name!r}).click()')
            elif op == 'input':
                lines.append(f'        self._find({name!r}).send_keys({str(p.get("value", ""))!r})')
            elif op == 'clear':
                lines.append(f'        self._find({name!r}).clear()')
            elif op == 'select':
                lines.append(f'        Select(self._find({name!r})).select_by_visible_text({str(p.get("value", ""))!r})')
            elif op == 'hover':
                lines.append('        from selenium.webdriver import ActionChains')
                lines.append(f'        ActionChains(self.driver).move_to_element(self._find({name!r})).perform()')
            elif op == 'press_key':
                lines.append('        from selenium.webdriver.common.keys import Keys')
                lines.append(f'        self._find({name!r}).send_keys(getattr(Keys, {str(p.get("key", ""))!r}, {str(p.get("key", ""))!r}))')
            else:
                lines.append(f'        # 未映射操作: {op}')
        lines.append('        return self')
    lines.append('')
    return '\n'.join(lines)
