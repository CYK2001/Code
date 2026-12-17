from django.conf import settings
from rest_framework import serializers

from apps.tasks.models import Task, TaskCaseResult, TaskStepResult


class TaskStepResultSerializer(serializers.ModelSerializer):
    screenshot_url = serializers.SerializerMethodField()

    class Meta:
        model = TaskStepResult
        fields = ['id', 'step_seq', 'description', 'operation', 'result', 'duration_ms',
                  'screenshot', 'screenshot_url', 'log', 'error_msg']

    def get_screenshot_url(self, obj):
        if not obj.screenshot:
            return ''
        return settings.MEDIA_URL.rstrip('/') + '/' + obj.screenshot.lstrip('/')


class TaskCaseResultSerializer(serializers.ModelSerializer):
    steps = serializers.SerializerMethodField()

    class Meta:
        model = TaskCaseResult
        fields = ['id', 'case', 'case_code', 'case_name', 'result', 'duration_ms', 'retry_no',
                  'error_msg', 'seq', 'started_at', 'finished_at', 'steps']

    def get_steps(self, obj):
        return TaskStepResultSerializer(obj.step_results.all().order_by('step_seq', 'id'), many=True).data


class TaskListSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name', read_only=True)
    plan_name = serializers.SerializerMethodField()
    env_name = serializers.SerializerMethodField()
    report_id = serializers.SerializerMethodField()
    notify_email = serializers.SerializerMethodField()
    duration_ms = serializers.IntegerField(read_only=True)
    pass_rate = serializers.FloatField(read_only=True)

    class Meta:
        model = Task
        fields = ['id', 'project', 'project_name', 'plan', 'plan_name', 'name', 'env', 'env_name',
                  'trigger_type', 'status', 'retry_times', 'worker_id', 'total_cases', 'passed_cases',
                  'failed_cases', 'skipped_cases', 'error_cases', 'pass_rate', 'error_msg',
                  'created_by_name', 'started_at', 'finished_at', 'heartbeat_at', 'created_at',
                  'report_id', 'notify_email', 'duration_ms']

    def get_plan_name(self, obj):
        return obj.plan.name if obj.plan else ''

    def get_env_name(self, obj):
        env_info = (obj.snapshot or {}).get('env') or {}
        return env_info.get('name') or (obj.env.name if obj.env else '')

    def get_report_id(self, obj):
        try:
            return obj.report.id
        except Exception:
            return None

    def get_notify_email(self, obj):
        """列表用邮件通知状态（短文案）；详情接口另有 notify_status（含收件人）。"""
        try:
            notify = (obj.report.summary or {}).get('notify')
        except Exception:
            return None
        if not notify:
            return None
        email = notify.get('email') or ''
        recipients = notify.get('email_recipients', '')
        if email == '发送成功':
            return {'state': 'success', 'short': '已发送',
                    'text': f'已发送至 {recipients}' if recipients else '已发送'}
        if email.startswith('skipped'):
            return {'state': 'info', 'short': '未发送', 'text': '未发送（未配置收件邮箱或计划通知）'}
        return {'state': 'danger', 'short': '发送失败', 'text': f'发送失败：{email}'}


class TaskDetailSerializer(TaskListSerializer):
    case_results = serializers.SerializerMethodField()
    notify_status = serializers.SerializerMethodField()

    class Meta(TaskListSerializer.Meta):
        fields = TaskListSerializer.Meta.fields + ['snapshot', 'case_results', 'notify_status']

    def get_case_results(self, obj):
        qs = obj.case_results.prefetch_related('step_results').order_by('seq', 'id')
        return TaskCaseResultSerializer(qs, many=True).data

    def get_notify_status(self, obj):
        """任务通知邮件发送状态（取自报告 summary.notify）。"""
        try:
            notify = (obj.report.summary or {}).get('notify')
        except Exception:
            return None
        if not notify:
            return None
        email = notify.get('email') or ''
        recipients = notify.get('email_recipients', '')
        if email == '发送成功':
            return {'state': 'success', 'recipients': recipients,
                    'text': f'已发送至 {recipients}' if recipients else '已发送'}
        if email.startswith('skipped'):
            return {'state': 'info', 'recipients': '', 'text': '未发送（未配置收件邮箱或计划通知）'}
        return {'state': 'danger', 'recipients': recipients, 'text': f'发送失败：{email}'}
