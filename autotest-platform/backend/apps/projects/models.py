from django.db import models


class Project(models.Model):
    STATUS_ACTIVE = 'active'
    STATUS_ARCHIVED = 'archived'
    STATUS_CHOICES = ((STATUS_ACTIVE, '进行中'), (STATUS_ARCHIVED, '已归档'))

    code = models.CharField('项目编码', max_length=64, unique=True)
    name = models.CharField('项目名称', max_length=128)
    description = models.TextField('项目描述', blank=True, default='')
    owner = models.ForeignKey('accounts.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='owned_projects')
    notify_emails = models.CharField('任务通知接收邮箱', max_length=512, blank=True, default='')
    status = models.CharField('状态', max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pm_project'
        ordering = ['-id']

    def __str__(self):
        return f'{self.code} {self.name}'


class ProjectMember(models.Model):
    ROLE_MANAGER = 'manager'
    ROLE_TESTER = 'tester'
    ROLE_GUEST = 'guest'
    ROLE_CHOICES = ((ROLE_MANAGER, '项目管理员'), (ROLE_TESTER, '测试工程师'), (ROLE_GUEST, '只读访客'))

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='project_members')
    project_role = models.CharField('项目角色', max_length=16, choices=ROLE_CHOICES, default=ROLE_TESTER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'pm_project_member'
        unique_together = ('project', 'user')


class Environment(models.Model):
    BROWSER_CHOICES = (('chrome', 'Chrome'), ('edge', 'Edge'), ('firefox', 'Firefox'))

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='environments')
    name = models.CharField('环境名称', max_length=64)
    base_url = models.CharField('被测系统地址', max_length=255)
    browser = models.CharField('浏览器', max_length=16, choices=BROWSER_CHOICES, default='edge')
    headless = models.BooleanField('无头模式', default=True)
    timeout = models.IntegerField('默认超时(秒)', default=10)
    username = models.CharField('登录账号', max_length=128, blank=True, default='')
    password_enc = models.CharField('登录密码(密文)', max_length=512, blank=True, default='')
    description = models.CharField('说明', max_length=255, blank=True, default='')
    is_default = models.BooleanField('默认环境', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'pm_environment'
        ordering = ['-is_default', 'id']

    def __str__(self):
        return f'{self.name}({self.base_url})'


class PomPage(models.Model):
    STATUS_ENABLED = 'enabled'
    STATUS_DISABLED = 'disabled'
    STATUS_CHOICES = ((STATUS_ENABLED, '启用'), (STATUS_DISABLED, '停用'))

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='pages')
    module = models.CharField('所属模块', max_length=128, blank=True, default='')
    name = models.CharField('页面名称', max_length=128)
    class_name = models.CharField('类名标识', max_length=128)
    route = models.CharField('页面路由', max_length=255, help_text='相对被测系统 base_url 的路径，或完整 URL')
    description = models.CharField('描述', max_length=255, blank=True, default='')
    status = models.CharField('状态', max_length=16, choices=STATUS_CHOICES, default=STATUS_ENABLED)
    version = models.IntegerField('当前版本号', default=0)
    created_by = models.ForeignKey('accounts.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pom_page'
        ordering = ['-id']
        unique_together = ('project', 'class_name')

    def __str__(self):
        return f'{self.name}({self.class_name})'


class PomElement(models.Model):
    LOCATOR_CHOICES = (
        ('id', 'ID'), ('css', 'CSS Selector'), ('xpath', 'XPath'),
        ('name', 'Name'), ('class_name', 'Class Name'), ('tag_name', 'Tag Name'),
        ('link_text', 'Link Text'), ('partial_link_text', 'Partial Link Text'),
    )
    WAIT_CHOICES = (
        ('visible', '等待可见'), ('presence', '等待存在'), ('clickable', '等待可点击'),
    )

    page = models.ForeignKey(PomPage, on_delete=models.CASCADE, related_name='elements')
    name = models.CharField('元素名称', max_length=128)
    locator_type = models.CharField('定位方式', max_length=32, choices=LOCATOR_CHOICES, default='css')
    locator_value = models.CharField('定位表达式', max_length=512)
    wait_condition = models.CharField('等待策略', max_length=16, choices=WAIT_CHOICES, default='visible')
    wait_timeout = models.IntegerField('等待超时(秒)', default=10)
    description = models.CharField('描述', max_length=255, blank=True, default='')
    seq = models.IntegerField('排序', default=0)

    class Meta:
        db_table = 'pom_element'
        ordering = ['seq', 'id']

    def __str__(self):
        return f'{self.name}:{self.locator_type}={self.locator_value}'


class PomAction(models.Model):
    page = models.ForeignKey(PomPage, on_delete=models.CASCADE, related_name='actions')
    name = models.CharField('动作名称', max_length=128)
    description = models.CharField('描述', max_length=255, blank=True, default='')
    seq = models.IntegerField('排序', default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pom_action'
        ordering = ['seq', 'id']

    def __str__(self):
        return f'{self.name}'


class PomActionStep(models.Model):
    action = models.ForeignKey(PomAction, on_delete=models.CASCADE, related_name='steps')
    element = models.ForeignKey(PomElement, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    operation = models.CharField('操作', max_length=32)
    params = models.JSONField('参数', default=dict, blank=True)
    description = models.CharField('描述', max_length=255, blank=True, default='')
    seq = models.IntegerField('序号', default=0)

    class Meta:
        db_table = 'pom_action_step'
        ordering = ['seq', 'id']


class PomPageVersion(models.Model):
    page = models.ForeignKey(PomPage, on_delete=models.CASCADE, related_name='versions')
    version = models.IntegerField('版本号')
    snapshot = models.JSONField('版本快照', default=dict)
    summary = models.CharField('变更摘要', max_length=255, blank=True, default='')
    created_by = models.ForeignKey('accounts.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'pom_page_version'
        ordering = ['-version']
        unique_together = ('page', 'version')


class TestCase(models.Model):
    STATUS_ENABLED = 'enabled'
    STATUS_DISABLED = 'disabled'
    STATUS_CHOICES = ((STATUS_ENABLED, '启用'), (STATUS_DISABLED, '停用'))
    PRIORITY_CHOICES = (('P0', 'P0'), ('P1', 'P1'), ('P2', 'P2'), ('P3', 'P3'))

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='cases')
    code = models.CharField('用例编号', max_length=64)
    name = models.CharField('用例名称', max_length=200)
    module = models.CharField('所属模块', max_length=128, blank=True, default='')
    priority = models.CharField('优先级', max_length=4, choices=PRIORITY_CHOICES, default='P1')
    preconditions = models.TextField('前置条件', blank=True, default='')
    description = models.TextField('描述', blank=True, default='')
    tags = models.CharField('标签', max_length=255, blank=True, default='')
    status = models.CharField('状态', max_length=16, choices=STATUS_CHOICES, default=STATUS_ENABLED)
    created_by = models.ForeignKey('accounts.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tc_case'
        ordering = ['-id']
        unique_together = ('project', 'code')

    def __str__(self):
        return f'{self.code} {self.name}'


class TestStep(models.Model):
    OPERATION_CHOICES = (
        ('open_page', '打开页面'), ('click', '点击'), ('input', '输入'), ('clear', '清空'),
        ('select', '下拉选择'), ('hover', '鼠标悬停'), ('press_key', '按键'), ('wait', '等待'),
        ('refresh', '刷新页面'), ('back', '浏览器后退'), ('execute_action', '调用页面动作'),
        ('assert', '断言'),
    )

    case = models.ForeignKey(TestCase, on_delete=models.CASCADE, related_name='steps')
    page = models.ForeignKey(PomPage, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    element = models.ForeignKey(PomElement, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    action = models.ForeignKey(PomAction, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    operation = models.CharField('操作', max_length=32, choices=OPERATION_CHOICES)
    params = models.JSONField('参数', default=dict, blank=True)
    assertion = models.JSONField('断言', default=dict, blank=True)
    description = models.CharField('步骤描述', max_length=255, blank=True, default='')
    seq = models.IntegerField('序号', default=0)

    class Meta:
        db_table = 'tc_step'
        ordering = ['seq', 'id']


class TestSuite(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='suites')
    name = models.CharField('套件名称', max_length=128)
    description = models.CharField('说明', max_length=255, blank=True, default='')
    created_by = models.ForeignKey('accounts.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tc_suite'
        ordering = ['-id']

    def __str__(self):
        return self.name


class SuiteCase(models.Model):
    suite = models.ForeignKey(TestSuite, on_delete=models.CASCADE, related_name='suite_cases')
    case = models.ForeignKey(TestCase, on_delete=models.CASCADE, related_name='case_suites')
    seq = models.IntegerField('顺序', default=0)

    class Meta:
        db_table = 'tc_suite_case'
        ordering = ['seq', 'id']
        unique_together = ('suite', 'case')


class TestPlan(models.Model):
    TRIGGER_MANUAL = 'manual'
    TRIGGER_CRON = 'cron'
    TRIGGER_CHOICES = ((TRIGGER_MANUAL, '手动执行'), (TRIGGER_CRON, '定时调度'))
    STATUS_CHOICES = (('enabled', '启用'), ('disabled', '停用'))

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='plans')
    name = models.CharField('计划名称', max_length=128)
    suite = models.ForeignKey(TestSuite, on_delete=models.CASCADE, related_name='plans')
    env = models.ForeignKey(Environment, on_delete=models.CASCADE, related_name='plans')
    trigger_type = models.CharField('触发方式', max_length=16, choices=TRIGGER_CHOICES, default=TRIGGER_MANUAL)
    cron_expr = models.CharField('Cron 表达式', max_length=64, blank=True, default='')
    retry_times = models.IntegerField('失败重试次数', default=0)
    notify_config = models.JSONField('通知配置', default=dict, blank=True)
    status = models.CharField('状态', max_length=16, choices=STATUS_CHOICES, default='enabled')
    created_by = models.ForeignKey('accounts.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    last_run_at = models.DateTimeField('最近触发时间', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tc_plan'
        ordering = ['-id']

    def __str__(self):
        return self.name
