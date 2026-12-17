from django.db import models


class Task(models.Model):
    STATUS_PENDING = 'pending'      # 待执行
    STATUS_QUEUED = 'queued'        # 排队中
    STATUS_RUNNING = 'running'      # 执行中
    STATUS_DONE = 'done'            # 已完成
    STATUS_CANCELLED = 'cancelled'  # 已取消
    STATUS_ERROR = 'error'          # 执行异常
    STATUS_CHOICES = (
        (STATUS_PENDING, '待执行'), (STATUS_QUEUED, '排队中'), (STATUS_RUNNING, '执行中'),
        (STATUS_DONE, '已完成'), (STATUS_CANCELLED, '已取消'), (STATUS_ERROR, '执行异常'),
    )

    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, related_name='tasks')
    plan = models.ForeignKey('projects.TestPlan', null=True, blank=True, on_delete=models.SET_NULL, related_name='tasks')
    name = models.CharField('任务名称', max_length=200)
    env = models.ForeignKey('projects.Environment', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    trigger_type = models.CharField('触发方式', max_length=16, default='manual')
    status = models.CharField('状态', max_length=16, choices=STATUS_CHOICES, default=STATUS_QUEUED, db_index=True)
    retry_times = models.IntegerField('失败重试次数', default=0)
    snapshot = models.JSONField('执行快照', default=dict)
    worker_id = models.CharField('执行节点', max_length=64, blank=True, default='')
    total_cases = models.IntegerField('用例总数', default=0)
    passed_cases = models.IntegerField('通过用例数', default=0)
    failed_cases = models.IntegerField('失败用例数', default=0)
    skipped_cases = models.IntegerField('跳过用例数', default=0)
    error_cases = models.IntegerField('错误用例数', default=0)
    pass_rate = models.DecimalField('通过率', max_digits=5, decimal_places=2, default=0)
    error_msg = models.TextField('异常信息', blank=True, default='')
    created_by = models.ForeignKey('accounts.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_by_name = models.CharField('创建人', max_length=64, blank=True, default='')
    started_at = models.DateTimeField('开始时间', null=True, blank=True)
    finished_at = models.DateTimeField('结束时间', null=True, blank=True)
    heartbeat_at = models.DateTimeField('心跳时间', null=True, blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'task_task'
        ordering = ['-id']

    def __str__(self):
        return f'{self.name}(#{self.id})'

    @property
    def executed_cases(self):
        return max(self.total_cases - self.skipped_cases, 0)

    @property
    def duration_ms(self):
        if self.started_at and self.finished_at:
            return int((self.finished_at - self.started_at).total_seconds() * 1000)
        return 0


class TaskCaseResult(models.Model):
    RESULT_CHOICES = (('passed', '通过'), ('failed', '失败'), ('skipped', '跳过'), ('error', '错误'))

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='case_results')
    case = models.ForeignKey('projects.TestCase', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    case_code = models.CharField('用例编号', max_length=64, blank=True, default='')
    case_name = models.CharField('用例名称', max_length=200, blank=True, default='')
    result = models.CharField('结果', max_length=16, choices=RESULT_CHOICES, default='failed')
    duration_ms = models.IntegerField('耗时(ms)', default=0)
    retry_no = models.IntegerField('重试序号', default=0)
    error_msg = models.TextField('错误信息', blank=True, default='')
    seq = models.IntegerField('顺序', default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'task_case_result'
        ordering = ['seq', 'id']


class TaskStepResult(models.Model):
    RESULT_CHOICES = (('passed', '通过'), ('failed', '失败'), ('skipped', '跳过'), ('error', '错误'))

    case_result = models.ForeignKey(TaskCaseResult, on_delete=models.CASCADE, related_name='step_results')
    step_seq = models.IntegerField('步骤序号', default=0)
    description = models.CharField('步骤描述', max_length=255, blank=True, default='')
    operation = models.CharField('操作', max_length=32, blank=True, default='')
    result = models.CharField('结果', max_length=16, choices=RESULT_CHOICES, default='passed')
    duration_ms = models.IntegerField('耗时(ms)', default=0)
    screenshot = models.CharField('截图路径', max_length=255, blank=True, default='')
    log = models.TextField('步骤日志', blank=True, default='')
    error_msg = models.TextField('错误信息', blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'task_step_result'
        ordering = ['step_seq', 'id']
