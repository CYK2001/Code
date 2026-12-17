import secrets
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.common.exceptions import BusinessError
from apps.common.utils import (BaseModelViewSetMixin, build_download_response, log_operation)
from apps.projects.access import scope_queryset
from apps.projects.views import ProjectRoleGuardMixin
from apps.reports.models import Report
from apps.reports.services import (export_report_pdf, render_report_html)


class ReportListSerializer(serializers.ModelSerializer):
    pass_rate = serializers.FloatField(read_only=True)
    project_name = serializers.CharField(source='project.name', read_only=True)
    task_name = serializers.CharField(source='task.name', read_only=True)
    task_status = serializers.CharField(source='task.status', read_only=True)
    counts = serializers.SerializerMethodField()
    duration_ms = serializers.SerializerMethodField()
    env_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Report
        fields = ['id', 'report_no', 'project', 'project_name', 'task', 'task_name', 'task_status',
                  'pass_rate', 'counts', 'duration_ms', 'env_name', 'archived', 'archived_at',
                  'created_by_name', 'created_at']

    def get_counts(self, obj):
        return (obj.summary or {}).get('counts', {})

    def get_duration_ms(self, obj):
        return ((obj.summary or {}).get('task') or {}).get('duration_ms', 0)

    def get_env_name(self, obj):
        return ((obj.summary or {}).get('env') or {}).get('name', '')

    def get_created_by_name(self, obj):
        return ((obj.summary or {}).get('task') or {}).get('created_by', '')


class ReportDetailSerializer(ReportListSerializer):
    summary = serializers.SerializerMethodField()
    share_url = serializers.SerializerMethodField()

    class Meta(ReportListSerializer.Meta):
        fields = ReportListSerializer.Meta.fields + ['summary', 'share_token', 'share_expires_at', 'share_url']

    def get_summary(self, obj):
        data = dict(obj.summary or {})
        # 兼容旧报告：cases 里缺 steps（步骤明细/截图）时从任务实时数据补齐
        cases = data.get('cases')
        if cases and obj.task_id and any(not c.get('steps') for c in cases):
            by_case = {cr.case_id: cr for cr in obj.task.case_results.prefetch_related('step_results')}
            for c in cases:
                if c.get('steps'):
                    continue
                cr = by_case.get(c.get('case_id'))
                if cr:
                    c['steps'] = [{
                        'seq': st.step_seq, 'description': st.description, 'operation': st.operation,
                        'result': st.result, 'duration_ms': st.duration_ms, 'log': st.log,
                        'error_msg': st.error_msg, 'screenshot': st.screenshot,
                    } for st in cr.step_results.all().order_by('step_seq', 'id')]
        return data

    def get_share_url(self, obj):
        if obj.share_token and obj.share_expires_at and obj.share_expires_at > timezone.now():
            return f'{settings.PUBLIC_BASE_URL}/share/report/{obj.share_token}'
        return ''


def _case_result_map(report):
    result = {}
    for c in (report.summary or {}).get('cases', []):
        result[c.get('case_code')] = c
    return result


class ReportViewSet(ProjectRoleGuardMixin, BaseModelViewSetMixin, viewsets.ReadOnlyModelViewSet):
    audit_module = '测试报告'
    serializer_class = ReportListSerializer
    perm_map = {
        'list': 'project:view', 'retrieve': 'project:view', 'export': 'project:view',
        'share': 'project:view', 'archive': 'project:view', 'compare': 'project:view',
    }

    def get_queryset(self):
        qs = scope_queryset(self.request.user, Report.objects.select_related('project', 'task', 'task__plan'))
        p = self.request.query_params
        if p.get('project'):
            qs = qs.filter(project_id=p.get('project'))
        if p.get('keyword'):
            from django.db.models import Q
            qs = qs.filter(Q(report_no__icontains=p.get('keyword')) | Q(task__name__icontains=p.get('keyword')))
        archived = p.get('archived')
        if archived in ('0', '1'):
            qs = qs.filter(archived=(archived == '1'))
        if p.get('date_from'):
            qs = qs.filter(created_at__date__gte=p.get('date_from'))
        if p.get('date_to'):
            qs = qs.filter(created_at__date__lte=p.get('date_to'))
        return qs.order_by('-id')

    def retrieve(self, request, *args, **kwargs):
        return Response(ReportDetailSerializer(self.get_object()).data)

    @action(detail=True, methods=['get'], url_path='export')
    def export(self, request, pk=None):
        report = self.get_object()
        fmt = (request.query_params.get('fmt') or 'html').lower()
        if fmt not in ('html', 'pdf', 'docx'):
            raise BusinessError('导出格式仅支持 html、pdf 或 docx（Word）')
        log_operation(request, self.audit_module, '导出报告', report.report_no, f'格式 {fmt}')
        if fmt == 'html':
            content = render_report_html(report.task, report).encode('utf-8')
            return build_download_response(content, f'测试报告_{report.report_no}.html', 'text/html; charset=utf-8')
        if fmt == 'docx':
            from apps.reports.services import export_report_docx
            docx_bytes = export_report_docx(report.task, report)
            return build_download_response(docx_bytes, f'测试报告_{report.report_no}.docx',
                                           'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        pdf_bytes = export_report_pdf(report.task, report)
        return build_download_response(pdf_bytes, f'测试报告_{report.report_no}.pdf', 'application/pdf')

    @action(detail=True, methods=['post'], url_path='share')
    def share(self, request, pk=None):
        report = self.get_object()
        try:
            days = int(request.data.get('days') or 7)
        except (TypeError, ValueError):
            raise BusinessError('有效期天数不合法')
        if days < 1 or days > 30:
            raise BusinessError('有效期须在 1-30 天之间')
        token = secrets.token_urlsafe(18)
        expires = timezone.now() + timedelta(days=days)
        report.share_token = token
        report.share_expires_at = expires
        report.save(update_fields=['share_token', 'share_expires_at'])
        url = f'{settings.PUBLIC_BASE_URL}/share/report/{token}'
        log_operation(request, self.audit_module, '分享报告', report.report_no, f'有效期 {days} 天')
        return Response({'share_token': token, 'share_url': url,
                         'share_expires_at': expires})

    @action(detail=True, methods=['post'], url_path='archive')
    def archive(self, request, pk=None):
        report = self.get_object()
        archived = str(request.data.get('archived', 'true')).lower() in ('1', 'true', 'yes', 'on')
        report.archived = archived
        report.archived_at = timezone.now() if archived else None
        report.save(update_fields=['archived', 'archived_at'])
        log_operation(request, self.audit_module, '归档报告' if archived else '取消归档', report.report_no)
        return Response(ReportDetailSerializer(report).data)

    @action(detail=False, methods=['get'], url_path='compare')
    def compare(self, request):
        base_id = request.query_params.get('base')
        target_id = request.query_params.get('target')
        if not base_id or not target_id:
            raise BusinessError('请选择要对比的两个报告')
        if str(base_id) == str(target_id):
            raise BusinessError('请选择两个不同的报告进行对比')
        base = self.get_queryset().filter(id=base_id).first()
        target = self.get_queryset().filter(id=target_id).first()
        if not base or not target:
            raise BusinessError('报告不存在或无权查看', status_code=404)
        bmap = _case_result_map(base)
        tmap = _case_result_map(target)
        bcounts = (base.summary or {}).get('counts', {})
        tcounts = (target.summary or {}).get('counts', {})
        new_failures, fixed, still_failed, changed = [], [], [], []
        failed_results = ('failed', 'error')
        for code in sorted(set(bmap) | set(tmap)):
            bc = bmap.get(code)
            tc = tmap.get(code)
            bres = bc.get('result') if bc else None
            tres = tc.get('result') if tc else None
            item = {
                'case_code': code,
                'case_name': (tc or bc or {}).get('case_name', ''),
                'base_result': bres, 'target_result': tres,
                'error_msg': (tc or {}).get('error_msg', '') if tres in failed_results else '',
            }
            if bres == tres:
                if tres in failed_results:
                    still_failed.append(item)
                continue
            changed.append(item)
            if tres in failed_results:
                new_failures.append(item)
            elif bres in failed_results and tres == 'passed':
                fixed.append(item)
        diff = {}
        for key in ('total', 'passed', 'failed', 'skipped', 'error'):
            diff[key] = int(tcounts.get(key, 0)) - int(bcounts.get(key, 0))
        return Response({
            'base': {'id': base.id, 'report_no': base.report_no, 'task_name': base.task.name,
                     'pass_rate': float(base.pass_rate or 0), 'counts': bcounts,
                     'created_at': base.created_at},
            'target': {'id': target.id, 'report_no': target.report_no, 'task_name': target.task.name,
                       'pass_rate': float(target.pass_rate or 0), 'counts': tcounts,
                       'created_at': target.created_at},
            'pass_rate_diff': round(float(target.pass_rate or 0) - float(base.pass_rate or 0), 2),
            'counts_diff': diff,
            'new_failures': new_failures,
            'fixed': fixed,
            'still_failed': still_failed,
            'changed': changed,
        })


def share_report_page(request, token):
    """公开分享页：返回服务端渲染的报告 HTML，无需登录。"""
    report = Report.objects.select_related('task', 'task__project').filter(share_token=token).first()
    if not report:
        return HttpResponse('<html><head><meta charset="utf-8"><title>链接无效</title></head><body>'
                            '<h3 style="font-family:sans-serif;padding:40px">报告分享链接无效或已失效。</h3></body></html>',
                            status=404, content_type='text/html; charset=utf-8')
    if report.share_expires_at and report.share_expires_at < timezone.now():
        return HttpResponse('<html><head><meta charset="utf-8"><title>链接已过期</title></head><body>'
                            '<h3 style="font-family:sans-serif;padding:40px">报告分享链接已过期，请联系报告所有者重新分享。</h3></body></html>',
                            status=410, content_type='text/html; charset=utf-8')
    html_str = render_report_html(report.task, report)
    # 页面顶部加免登录下载 HTML 的入口
    bar = (f'<div style="max-width:1000px;margin:0 auto;padding:12px 32px;background:#1f2d3d;'
           f'font-family:sans-serif;font-size:13px">'
           f'<a href="{token}/download" download style="color:#fff;text-decoration:none">'
           f'⬇ 下载 HTML 报告（离线可看，无需登录）</a></div>')
    html_str = html_str.replace('<body><div class="wrap">', f'<body>{bar}<div class="wrap">', 1)
    return HttpResponse(html_str, content_type='text/html; charset=utf-8')


def share_report_download(request, token):
    """公开下载报告 HTML 文件（自包含、截图内嵌 base64，离线可看），无需登录。"""
    report = Report.objects.select_related('task', 'task__project').filter(share_token=token).first()
    if not report:
        return HttpResponse('报告分享链接无效或已失效。', status=404, content_type='text/plain; charset=utf-8')
    if report.share_expires_at and report.share_expires_at < timezone.now():
        return HttpResponse('报告分享链接已过期，请联系报告所有者重新分享。', status=410,
                            content_type='text/plain; charset=utf-8')
    html_str = render_report_html(report.task, report)
    resp = HttpResponse(html_str.encode('utf-8'), content_type='text/html; charset=utf-8')
    resp['Content-Disposition'] = f"attachment; filename*=UTF-8''{quote(f'测试报告_{report.report_no}.html')}"
    return resp
