from django.db import models


class Report(models.Model):
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, related_name='reports')
    task = models.OneToOneField('tasks.Task', on_delete=models.CASCADE, related_name='report')
    report_no = models.CharField('报告编号', max_length=40, unique=True)
    pass_rate = models.DecimalField('通过率', max_digits=5, decimal_places=2, default=0)
    summary = models.JSONField('报告摘要', default=dict)
    archived = models.BooleanField('已归档', default=False)
    archived_at = models.DateTimeField('归档时间', null=True, blank=True)
    share_token = models.CharField('分享令牌', max_length=64, blank=True, default='', db_index=True)
    share_expires_at = models.DateTimeField('分享过期时间', null=True, blank=True)
    created_at = models.DateTimeField('生成时间', auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'rpt_report'
        ordering = ['-id']

    def __str__(self):
        return self.report_no
