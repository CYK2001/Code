import time

from django.core.management.base import BaseCommand

from apps.tasks.worker import run_scheduler_tick


class Command(BaseCommand):
    help = '启动定时调度器：按各测试计划的 Cron 表达式提交测试任务'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='仅检查一次当前分钟命中的计划后退出')

    def handle(self, *args, **options):
        if options['once']:
            submitted = run_scheduler_tick()
            self.stdout.write(self.style.SUCCESS(f'本次触发任务: {submitted or "无"}'))
            return
        self.stdout.write(self.style.SUCCESS('调度器已启动（Ctrl+C 退出）'))
        try:
            while True:
                submitted = run_scheduler_tick()
                if submitted:
                    self.stdout.write(f'触发任务: {submitted}')
                time.sleep(15)
        except KeyboardInterrupt:
            self.stdout.write('\n调度器已停止')
