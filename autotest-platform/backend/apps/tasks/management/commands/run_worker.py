import signal
import sys

from django.core.management.base import BaseCommand

from apps.tasks.worker import Worker


class Command(BaseCommand):
    help = '启动执行节点（Worker）：领取排队任务，驱动浏览器执行用例并生成报告'

    def add_arguments(self, parser):
        parser.add_argument('--worker-id', default=None, help='执行节点标识，默认自动生成')
        parser.add_argument('--concurrency', type=int, default=2, help='单节点并发任务数（1-8）')
        parser.add_argument('--once', action='store_true', help='处理完当前队列后退出（调试/测试用）')
        parser.add_argument('--no-scheduler', action='store_true', help='不附带定时调度线程')

    def handle(self, *args, **options):
        concurrency = max(1, min(int(options['concurrency']), 8))
        worker = Worker(worker_id=options['worker_id'], concurrency=concurrency)
        if options['once']:
            processed = worker.run_once()
            self.stdout.write(self.style.SUCCESS(f'本次处理任务 {processed} 个'))
            return
        self.stdout.write(self.style.SUCCESS(f'Worker {worker.worker_id} 启动（并发 {concurrency}）'))

        def _stop(signum, frame):
            self.stdout.write('收到退出信号，正在停止...')
            sys.exit(0)

        try:
            signal.signal(signal.SIGTERM, _stop)
        except Exception:
            pass
        try:
            worker.run_forever(with_scheduler=not options['no_scheduler'])
        except KeyboardInterrupt:
            self.stdout.write('\nWorker 已停止')
