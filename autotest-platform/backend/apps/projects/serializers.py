import re

from rest_framework import serializers

from apps.common.exceptions import BusinessError
from apps.projects.models import (Environment, PomAction, PomActionStep, PomElement, PomPage,
                                  PomPageVersion, Project, ProjectMember, TestCase,
                                  TestPlan, TestStep, TestSuite)

STEP_ELEMENT_OPS = {'click', 'input', 'clear', 'select', 'hover', 'press_key'}
ASSERT_TYPES = [
    ('element_visible', '元素可见'), ('element_exists', '元素存在'),
    ('text_equals', '文本等于'), ('text_contains', '文本包含'),
    ('value_equals', '输入值等于'), ('url_contains', 'URL 包含'),
    ('title_contains', '标题包含'),
]
ASSERT_NEED_ELEMENT = {'element_visible', 'element_exists', 'text_equals', 'text_contains', 'value_equals'}


# ------------------------------ 项目 / 成员 / 环境 ------------------------------
class ProjectSerializer(serializers.ModelSerializer):
    owner_name = serializers.SerializerMethodField()
    member_count = serializers.SerializerMethodField()
    env_count = serializers.SerializerMethodField()
    page_count = serializers.SerializerMethodField()
    case_count = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = ['id', 'code', 'name', 'description', 'owner', 'owner_name', 'status',
                  'notify_emails',
                  'member_count', 'env_count', 'page_count', 'case_count', 'my_role',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'owner', 'status', 'created_at', 'updated_at']

    def validate_notify_emails(self, val):
        emails = [x.strip() for x in (val or '').replace('；', ';').replace(';', ',').split(',') if x.strip()]
        import re as _re
        for x in emails:
            if not _re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', x):
                raise serializers.ValidationError(f'邮箱格式不正确：{x}')
        return ','.join(emails)

    def get_owner_name(self, obj):
        return obj.owner.name or obj.owner.username if obj.owner else ''

    def get_member_count(self, obj):
        return obj.members.count()

    def get_env_count(self, obj):
        return obj.environments.count()

    def get_page_count(self, obj):
        return obj.pages.count()

    def get_case_count(self, obj):
        return obj.cases.count()

    def get_my_role(self, obj):
        request = self.context.get('request')
        if not request:
            return ''
        if request.user.is_superuser or request.user.get_data_scope() == 'ALL':
            return 'admin'
        m = ProjectMember.objects.filter(project=obj, user_id=request.user.id).first()
        return m.project_role if m else ''


class ProjectMemberSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    name = serializers.CharField(source='user.name', read_only=True)
    email = serializers.CharField(source='user.email', read_only=True)
    department = serializers.CharField(source='user.department', read_only=True)

    class Meta:
        model = ProjectMember
        fields = ['id', 'user', 'username', 'name', 'email', 'department', 'project_role', 'joined_at']


class EnvironmentSerializer(serializers.ModelSerializer):
    has_password = serializers.SerializerMethodField()
    password_masked = serializers.SerializerMethodField()

    class Meta:
        model = Environment
        fields = ['id', 'project', 'name', 'base_url', 'browser', 'headless', 'timeout',
                  'username', 'has_password', 'password_masked', 'description', 'is_default', 'created_at']
        read_only_fields = ['id', 'project', 'created_at']

    def get_has_password(self, obj):
        return bool(obj.password_enc)

    def get_password_masked(self, obj):
        return '******' if obj.password_enc else ''

    def validate_base_url(self, value):
        value = value.strip()
        if not re.match(r'^https?://[^\s]+$', value):
            raise serializers.ValidationError('被测系统地址须以 http:// 或 https:// 开头')
        return value.rstrip('/')

    def validate_timeout(self, value):
        if value < 1 or value > 120:
            raise serializers.ValidationError('超时时间须在 1-120 秒之间')
        return value


# ------------------------------ POM ------------------------------
class PomElementSerializer(serializers.ModelSerializer):
    class Meta:
        model = PomElement
        fields = ['id', 'page', 'name', 'locator_type', 'locator_value', 'wait_condition',
                  'wait_timeout', 'description', 'seq']
        read_only_fields = ['id', 'page']

    def validate_name(self, value):
        if not value.strip():
            raise serializers.ValidationError('元素名称不能为空')
        return value.strip()

    def validate_locator_value(self, value):
        if not value.strip():
            raise serializers.ValidationError('定位表达式不能为空')
        return value.strip()

    def validate_wait_timeout(self, value):
        if value < 1 or value > 120:
            raise serializers.ValidationError('等待超时须在 1-120 秒之间')
        return value


class PomActionStepSerializer(serializers.ModelSerializer):
    element_name = serializers.SerializerMethodField()

    class Meta:
        model = PomActionStep
        fields = ['id', 'element', 'element_name', 'operation', 'params', 'description', 'seq']
        read_only_fields = ['id']

    def get_element_name(self, obj):
        return obj.element.name if obj.element else ''


class PomActionSerializer(serializers.ModelSerializer):
    steps = PomActionStepSerializer(many=True, read_only=True)
    step_count = serializers.SerializerMethodField()

    class Meta:
        model = PomAction
        fields = ['id', 'page', 'name', 'description', 'seq', 'steps', 'step_count', 'created_at', 'updated_at']
        read_only_fields = ['id', 'page', 'created_at', 'updated_at']

    def get_step_count(self, obj):
        return len(obj.steps.all())


class PomPageSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    element_count = serializers.SerializerMethodField()
    action_count = serializers.SerializerMethodField()
    project_name = serializers.CharField(source='project.name', read_only=True)

    class Meta:
        model = PomPage
        fields = ['id', 'project', 'project_name', 'module', 'name', 'class_name', 'route', 'description',
                  'status', 'version', 'created_by_name', 'element_count', 'action_count',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'project', 'version', 'created_at', 'updated_at']

    def get_created_by_name(self, obj):
        if not obj.created_by:
            return ''
        return obj.created_by.name or obj.created_by.username

    def get_element_count(self, obj):
        return obj.elements.count()

    def get_action_count(self, obj):
        return obj.actions.count()

    def validate_class_name(self, value):
        value = value.strip()
        if not re.match(r'^[A-Za-z_][A-Za-z0-9_]{1,63}$', value):
            raise serializers.ValidationError('类名须以字母或下划线开头，仅包含字母、数字、下划线')
        return value

    def validate_route(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('页面路由不能为空')
        return value


class PomPageVersionSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PomPageVersion
        fields = ['id', 'page', 'version', 'summary', 'created_by_name', 'created_at']
        read_only_fields = fields

    def get_created_by_name(self, obj):
        if not obj.created_by:
            return ''
        return obj.created_by.name or obj.created_by.username


class PomPageVersionDetailSerializer(PomPageVersionSerializer):
    class Meta(PomPageVersionSerializer.Meta):
        fields = PomPageVersionSerializer.Meta.fields + ['snapshot']


# ------------------------------ 用例 / 套件 / 计划 ------------------------------
class TestStepSerializer(serializers.ModelSerializer):
    page_name = serializers.SerializerMethodField()
    element_name = serializers.SerializerMethodField()
    action_name = serializers.SerializerMethodField()

    class Meta:
        model = TestStep
        fields = ['id', 'page', 'page_name', 'element', 'element_name', 'action', 'action_name',
                  'operation', 'params', 'assertion', 'description', 'seq']
        read_only_fields = ['id']

    def get_page_name(self, obj):
        return obj.page.name if obj.page else ''

    def get_element_name(self, obj):
        return obj.element.name if obj.element else ''

    def get_action_name(self, obj):
        return obj.action.name if obj.action else ''


class TestCaseListSerializer(serializers.ModelSerializer):
    step_count = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    project_name = serializers.CharField(source='project.name', read_only=True)
    page_id = serializers.SerializerMethodField()
    page_name = serializers.SerializerMethodField()

    class Meta:
        model = TestCase
        fields = ['id', 'project', 'project_name', 'code', 'name', 'module', 'priority', 'preconditions',
                  'description', 'tags', 'status', 'step_count', 'page_id', 'page_name',
                  'created_by_name', 'created_at', 'updated_at']

    def _first_page_step(self, obj):
        """用例归属页面：按序取第一个指定了页面对象的步骤（通常为「打开页面」步）。"""
        cached = getattr(obj, '_first_page_step', None)
        if cached != 'none' and cached is not None:
            return cached
        step = None
        for st in obj.steps.all():  # Meta ordering: seq, id
            if st.page_id:
                step = st
                break
        obj._first_page_step = step if step else 'none'
        return step

    def get_page_id(self, obj):
        st = self._first_page_step(obj)
        return st.page_id if st else None

    def get_page_name(self, obj):
        st = self._first_page_step(obj)
        return (st.page.name if st and st.page else '') or ''

    def get_step_count(self, obj):
        return obj.steps.count()

    def get_created_by_name(self, obj):
        if not obj.created_by:
            return ''
        return obj.created_by.name or obj.created_by.username


class TestCaseDetailSerializer(TestCaseListSerializer):
    steps = TestStepSerializer(many=True, read_only=True)

    class Meta(TestCaseListSerializer.Meta):
        fields = TestCaseListSerializer.Meta.fields + ['steps']


class TestSuiteSerializer(serializers.ModelSerializer):
    case_count = serializers.SerializerMethodField()
    case_ids = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    project_name = serializers.CharField(source='project.name', read_only=True)

    class Meta:
        model = TestSuite
        fields = ['id', 'project', 'project_name', 'name', 'description', 'case_count', 'case_ids',
                  'created_by_name', 'created_at', 'updated_at']
        read_only_fields = ['id', 'project', 'created_at', 'updated_at']

    def get_case_count(self, obj):
        return obj.suite_cases.count()

    def get_case_ids(self, obj):
        return [sc.case_id for sc in obj.suite_cases.all().order_by('seq', 'id')]

    def get_created_by_name(self, obj):
        if not obj.created_by:
            return ''
        return obj.created_by.name or obj.created_by.username


class TestPlanSerializer(serializers.ModelSerializer):
    suite_name = serializers.CharField(source='suite.name', read_only=True)
    env_name = serializers.CharField(source='env.name', read_only=True)
    project_name = serializers.CharField(source='project.name', read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = TestPlan
        fields = ['id', 'project', 'project_name', 'name', 'suite', 'suite_name', 'env', 'env_name',
                  'trigger_type', 'cron_expr', 'retry_times', 'notify_config', 'status',
                  'created_by_name', 'last_run_at', 'created_at', 'updated_at']
        read_only_fields = ['id', 'project', 'last_run_at', 'created_at', 'updated_at']

    def get_created_by_name(self, obj):
        if not obj.created_by:
            return ''
        return obj.created_by.name or obj.created_by.username

    def validate(self, attrs):
        trigger_type = attrs.get('trigger_type', getattr(self.instance, 'trigger_type', 'manual'))
        cron_expr = attrs.get('cron_expr', getattr(self.instance, 'cron_expr', ''))
        if trigger_type == 'cron':
            if not cron_expr or len(cron_expr.split()) != 5:
                raise serializers.ValidationError({'cron_expr': '定时调度须填写 5 段 Cron 表达式，如 0 2 * * *'})
            from apps.tasks.cron import validate_cron
            if not validate_cron(cron_expr):
                raise serializers.ValidationError({'cron_expr': 'Cron 表达式格式不合法'})
        retry = attrs.get('retry_times', getattr(self.instance, 'retry_times', 0))
        if retry is not None and (retry < 0 or retry > 5):
            raise serializers.ValidationError({'retry_times': '重试次数须在 0-5 之间'})
        notify = attrs.get('notify_config')
        if notify is not None and not isinstance(notify, dict):
            raise serializers.ValidationError({'notify_config': '通知配置须为对象'})
        if trigger_type == 'cron' or True:
            suite = attrs.get('suite', getattr(self.instance, 'suite', None))
            env = attrs.get('env', getattr(self.instance, 'env', None))
            project = getattr(self.instance, 'project', None)
            if project and suite and suite.project_id != project.id:
                raise serializers.ValidationError({'suite': '套件不属于当前项目'})
            if project and env and env.project_id != project.id:
                raise serializers.ValidationError({'env': '环境不属于当前项目'})
        return attrs


# ------------------------------ 步骤合法性校验 ------------------------------
def validate_step_payload(step, project_id):
    """校验单个步骤的字段组合是否合法，返回标准化后的 dict。"""
    operation = step.get('operation')
    page_id = step.get('page')
    element_id = step.get('element')
    action_id = step.get('action')
    params = step.get('params') or {}
    assertion = step.get('assertion') or {}

    if not isinstance(params, dict):
        raise BusinessError('步骤参数 params 须为对象')
    if not isinstance(assertion, dict):
        raise BusinessError('步骤断言 assertion 须为对象')

    page = None
    if page_id:
        page = PomPage.objects.filter(id=page_id, project_id=project_id).first()
        if not page:
            raise BusinessError(f'页面对象不存在或不属于当前项目: {page_id}')
    element = None
    if element_id:
        element = PomElement.objects.filter(id=element_id).select_related('page').first()
        if not element or element.page.project_id != project_id:
            raise BusinessError(f'页面元素不存在或不属于当前项目: {element_id}')
        if page and element.page_id != page.id:
            raise BusinessError(f'元素“{element.name}”不属于页面“{page.name}”')
    action_obj = None
    if action_id:
        action_obj = PomAction.objects.filter(id=action_id).select_related('page').first()
        if not action_obj or action_obj.page.project_id != project_id:
            raise BusinessError(f'页面动作不存在或不属于当前项目: {action_id}')

    if operation == 'open_page':
        if not page:
            raise BusinessError('“打开页面”步骤必须选择页面对象')
        params = {}
    elif operation in STEP_ELEMENT_OPS:
        if not element:
            raise BusinessError(f'“{operation}”步骤必须选择页面元素')
        if operation == 'input':
            if 'value' not in params or str(params.get('value')) == '':
                # 允许输入空字符串，但必须显式给出 value 键
                if 'value' not in params:
                    raise BusinessError('“输入”步骤必须提供 params.value')
        if operation == 'select' and 'value' not in params:
            raise BusinessError('“下拉选择”步骤必须提供 params.value')
        if operation == 'press_key' and not params.get('key'):
            raise BusinessError('“按键”步骤必须提供 params.key')
        if not page:
            page = element.page
    elif operation == 'execute_action':
        if not action_obj:
            raise BusinessError('“调用页面动作”步骤必须选择页面动作')
        if not page:
            page = action_obj.page
        params = {}
    elif operation == 'assert':
        atype = assertion.get('type')
        if atype not in dict(ASSERT_TYPES):
            raise BusinessError('断言类型不合法')
        if atype in ASSERT_NEED_ELEMENT:
            if not element:
                raise BusinessError('该断言必须选择页面元素')
            if not page:
                page = element.page
            if atype in ('text_equals', 'text_contains', 'value_equals'):
                if 'value' not in assertion:
                    raise BusinessError('断言必须提供比较值 value')
        elif atype in ('url_contains', 'title_contains'):
            if not assertion.get('value'):
                raise BusinessError('断言必须提供比较值 value')
    elif operation == 'inject_cookies':
        raw = str(params.get('cookies', '')).strip()
        if not raw:
            raise BusinessError('“注入Cookie”步骤必须提供 params.cookies（格式：名=值，多个用分号分隔）')
        cookies = []
        for item in raw.split(';'):
            item = item.strip()
            if not item:
                continue
            if '=' not in item:
                raise BusinessError(f'Cookie 格式不正确: {item}（应为 名=值）')
            name, _, value = item.partition('=')
            name = name.strip()
            if not name:
                raise BusinessError(f'Cookie 格式不正确: {item}（Cookie 名不能为空）')
            cookies.append({'name': name, 'value': value.strip()})
        if not cookies:
            raise BusinessError('“注入Cookie”步骤未解析到有效 Cookie')
        url = str(params.get('url') or '').strip()
        params = {'cookies': cookies, 'url': url}
    elif operation == 'wait':
        try:
            seconds = float(params.get('seconds', 1))
        except (TypeError, ValueError):
            raise BusinessError('等待时间须为数字')
        if seconds <= 0 or seconds > 60:
            raise BusinessError('等待时间须在 0-60 秒之间')
        params = {'seconds': seconds}
    elif operation in ('refresh', 'back'):
        pass
    else:
        raise BusinessError(f'不支持的步骤操作: {operation}')

    return {
        'page': page, 'element': element, 'action': action_obj, 'operation': operation,
        'params': params, 'assertion': assertion,
        'description': step.get('description', '') or '', 'seq': step.get('seq', 0) or 0,
    }


def validate_action_step_payload(step, page):
    """校验页面动作内的步骤（仅允许元素操作）。"""
    operation = step.get('operation')
    if operation not in STEP_ELEMENT_OPS:
        raise BusinessError(f'页面动作仅支持元素操作，不支持: {operation}')
    element_id = step.get('element')
    element = PomElement.objects.filter(id=element_id, page=page).first()
    if not element:
        raise BusinessError('页面动作的步骤必须选择本页面下的元素')
    params = step.get('params') or {}
    if not isinstance(params, dict):
        raise BusinessError('步骤参数 params 须为对象')
    if operation == 'input' and 'value' not in params:
        raise BusinessError('“输入”步骤必须提供 params.value')
    if operation == 'select' and 'value' not in params:
        raise BusinessError('“下拉选择”步骤必须提供 params.value')
    return {
        'element': element, 'operation': operation, 'params': params,
        'description': step.get('description', '') or '', 'seq': step.get('seq', 0) or 0,
    }
