from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.common.exceptions import BusinessError
from apps.common.utils import BaseModelViewSetMixin, log_operation
from apps.projects.access import scope_queryset
from apps.projects.views import ProjectRoleGuardMixin
from apps.reports.models import Report
from apps.reports.services import send_task_email
from apps.tasks.models import Task
from apps.tasks.serializers import TaskDetailSerializer, TaskListSerializer


class TaskViewSet(ProjectRoleGuardMixin, BaseModelViewSetMixin, viewsets.ReadOnlyModelViewSet):
    audit_module = '测试任务'
    serializer_class = TaskListSerializer
    perm_map = {
        'list': 'project:view', 'retrieve': 'project:view', 'cancel': 'project:view',
        'resend_email': 'project:view',
    }

    def get_queryset(self):
        qs = scope_queryset(self.request.user, Task.objects.select_related('project', 'plan', 'env'))
        p = self.request.query_params
        if p.get('project'):
            qs = qs.filter(project_id=p.get('project'))
        if p.get('status'):
            qs = qs.filter(status=p.get('status'))
        if p.get('trigger_type'):
            qs = qs.filter(trigger_type=p.get('trigger_type'))
        if p.get('keyword'):
            qs = qs.filter(Q(name__icontains=p.get('keyword')) | Q(id=int(p.get('keyword')) if str(p.get('keyword')).isdigit() else 0))
        if p.get('mine') in ('1', 'true'):
            qs = qs.filter(created_by=self.request.user)
        return qs.order_by('-id')

    def retrieve(self, request, *args, **kwargs):
        return Response(TaskDetailSerializer(self.get_object()).data)

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel(self, request, pk=None):
        task = self.get_object()
        if task.status not in (Task.STATUS_PENDING, Task.STATUS_QUEUED, Task.STATUS_RUNNING):
            raise BusinessError('任务已结束，无法取消')
        now = timezone.now()
        updated = Task.objects.filter(id=task.id, status__in=[
            Task.STATUS_PENDING, Task.STATUS_QUEUED, Task.STATUS_RUNNING
        ]).update(status=Task.STATUS_CANCELLED, finished_at=now, heartbeat_at=now)
        if not updated:
            raise BusinessError('任务状态已变更，请刷新后重试')
        log_operation(request, self.audit_module, '取消任务', f'#{task.id} {task.name}')
        task.refresh_from_db()
        return Response(TaskDetailSerializer(task).data)

    @action(detail=True, methods=['post'], url_path='resend-email')
    def resend_email(self, request, pk=None):
        """重发任务通知邮件（用于 SMTP 限流瞬断等导致首次发送失败后的补发）。
        收件人按当前计划通知配置 + 项目收件邮箱重新计算，HTML 报告随邮件附上；
        发送结果回写报告 summary.notify，前端邮件通知状态即时刷新。"""
        task = self.get_object()
        if task.status in (Task.STATUS_PENDING, Task.STATUS_QUEUED, Task.STATUS_RUNNING):
            raise BusinessError('任务尚未结束，结束后才能重发通知邮件')
        report = Report.objects.filter(task=task).first()
        if not report:
            raise BusinessError('该任务没有测试报告，无法发送通知邮件')
        ok, detail, recipients = send_task_email(task, report)
        summary = dict(report.summary or {})
        notify = dict(summary.get('notify') or {})
        notify['email'] = detail if ok else f'failed: {detail}'
        notify['email_recipients'] = '、'.join(recipients)
        summary['notify'] = notify
        report.summary = summary
        report.save(update_fields=['summary'])
        log_operation(request, self.audit_module, '重发通知邮件',
                      f'#{task.id} {task.name} -> {"、".join(recipients) or "无收件人"}')
        if not ok:
            raise BusinessError(f'重发失败：{detail}')
        task.refresh_from_db()
        return Response(TaskDetailSerializer(task).data)
