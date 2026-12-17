"""任务快照构建与提交。"""
from django.utils import timezone

from apps.common.exceptions import BusinessError
from apps.common.utils import decrypt_text
from apps.projects.models import PomPage, TestCase
from apps.tasks.models import Task


def _serialize_pages(page_ids):
    result = {}
    pages = PomPage.objects.filter(id__in=list(page_ids)).prefetch_related('elements', 'actions__steps')
    for p in pages:
        result[str(p.id)] = {
            'id': p.id, 'name': p.name, 'class_name': p.class_name, 'route': p.route,
            'elements': {
                str(e.id): {
                    'id': e.id, 'name': e.name, 'locator_type': e.locator_type,
                    'locator_value': e.locator_value, 'wait_condition': e.wait_condition,
                    'wait_timeout': e.wait_timeout,
                } for e in p.elements.all()
            },
            'actions': {
                str(a.id): {
                    'id': a.id, 'name': a.name,
                    'steps': [{
                        'element_id': s.element_id, 'operation': s.operation,
                        'params': s.params or {}, 'description': s.description,
                    } for s in a.steps.all().order_by('seq', 'id')],
                } for a in p.actions.all()
            },
        }
    return result


def build_snapshot(project, env, cases, meta=None):
    page_ids = set()
    case_payload = []
    for case in cases:
        steps = list(case.steps.select_related('page', 'element', 'action').order_by('seq', 'id'))
        step_payload = []
        for s in steps:
            pid = s.page_id
            if not pid and s.element_id and s.element:
                pid = s.element.page_id
            if not pid and s.action_id and s.action:
                pid = s.action.page_id
            if pid:
                page_ids.add(pid)
            step_payload.append({
                'seq': s.seq, 'operation': s.operation, 'description': s.description,
                'page_id': pid, 'element_id': s.element_id, 'action_id': s.action_id,
                'params': s.params or {}, 'assertion': s.assertion or {},
            })
        case_payload.append({
            'id': case.id, 'code': case.code, 'name': case.name,
            'priority': case.priority, 'steps': step_payload,
        })

    env_payload = None
    if env:
        env_payload = {
            'id': env.id, 'name': env.name, 'base_url': env.base_url,
            'browser': env.browser, 'headless': bool(env.headless), 'timeout': env.timeout,
            'username': env.username, 'password': decrypt_text(env.password_enc),
        }
    payload = {
        'env': env_payload,
        'pages': _serialize_pages(page_ids),
        'cases': case_payload,
        'meta': dict(meta or {}, generated_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S')),
    }
    return payload


def create_task(project, env, cases, *, plan=None, created_by=None, name='', trigger_type='manual',
                retry_times=0, meta=None):
    cases = list(cases)
    if not cases:
        raise BusinessError('没有可执行的用例，请检查套件配置或用例状态')
    if env is None:
        raise BusinessError('未指定测试环境')
    if env.project_id != project.id:
        raise BusinessError('测试环境不属于当前项目')
    if not name:
        name = f'{project.name} 手工任务 {timezone.localtime():%m-%d %H:%M:%S}'
    actor_name = ''
    if created_by is not None:
        actor_name = getattr(created_by, 'name', '') or getattr(created_by, 'username', '')
    meta = dict(meta or {})
    if plan is not None:
        meta.update({'plan_id': plan.id, 'plan_name': plan.name})
    meta.update({'project_id': project.id, 'project_name': project.name})
    task = Task.objects.create(
        project=project, plan=plan, name=name, env=env, trigger_type=trigger_type,
        status=Task.STATUS_QUEUED, retry_times=retry_times,
        total_cases=len(cases),
        snapshot=build_snapshot(project, env, cases, meta),
        created_by=created_by, created_by_name=actor_name,
    )
    return task


def submit_plan(plan, user=None, trigger_type='manual'):
    if plan.project.status == 'archived':
        raise BusinessError('项目已归档，不能执行测试计划')
    suite_cases = list(plan.suite.suite_cases.select_related('case').order_by('seq', 'id'))
    cases = [sc.case for sc in suite_cases if sc.case.status == TestCase.STATUS_ENABLED]
    if not cases:
        raise BusinessError('套件中没有处于启用状态的用例，无法执行')
    name = f'{plan.name} - {timezone.localtime():%m-%d %H:%M:%S}'
    task = create_task(plan.project, plan.env, cases, plan=plan, created_by=user or plan.created_by,
                       name=name, trigger_type=trigger_type, retry_times=plan.retry_times,
                       meta={'suite_id': plan.suite_id, 'suite_name': plan.suite.name,
                             'notify_config': plan.notify_config or {}})
    plan.last_run_at = timezone.now()
    plan.save(update_fields=['last_run_at'])
    return task


def submit_case_debug(case, env, user=None):
    if case.project.status == 'archived':
        raise BusinessError('项目已归档，不能调试用例')
    if not case.steps.exists():
        raise BusinessError('用例没有任何步骤，无法执行')
    if env is None:
        raise BusinessError('请选择测试环境')
    return create_task(
        case.project, env, [case], created_by=user, trigger_type='debug',
        name=f'调试：{case.code} {case.name}', retry_times=0,
        meta={'case_id': case.id, 'debug': True},
    )
