"""执行节点 Worker 与定时调度器。"""
import logging
import threading
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.utils import timezone

from apps.common.exceptions import BusinessError
from apps.projects.models import TestPlan
from apps.tasks.cron import cron_match
from apps.tasks.engine import claim_next_task, kill_registered_drivers, recover_stale_tasks, run_task

logger = logging.getLogger('worker')


def _run_claimed(task_id, worker_id, on_done=None):
    try:
        run_task(task_id, worker_id)
    except Exception:
        logger.exception('worker 执行任务 #%s 未捕获异常', task_id)
    finally:
        try:
            connection.close()
        except Exception:
            pass
        if on_done:
            on_done(task_id)


class Worker:
    def __init__(self, worker_id=None, concurrency=2):
        self.worker_id = worker_id or f'worker-{uuid.uuid4().hex[:6]}'
        self.concurrency = max(1, int(concurrency))
        self.running = {}

    def _cleanup(self, task_id=None):
        """清理已完成线程；task_id 为任务完成回调传入的参数，被忽略。"""
        done = [tid for tid, th in self.running.items() if not th.is_alive()]
        for tid in done:
            self.running.pop(tid, None)

    def run_once(self):
        """处理当前队列中所有排队任务后返回（用于测试/一次性执行）。"""
        processed = 0
        while True:
            self._cleanup()
            task = claim_next_task(self.worker_id)
            if not task:
                break
            _run_claimed(task.id, self.worker_id)
            processed += 1
        return processed

    def run_forever(self, with_scheduler=True):
        logger.info('Worker %s 启动，并发 %s', self.worker_id, self.concurrency)
        last_recover = 0.0
        last_sched_check = 0.0
        while True:
            try:
                now_ts = time.time()
                if now_ts - last_recover > 10:
                    last_recover = now_ts
                    recover_stale_tasks()
                if with_scheduler and now_ts - last_sched_check >= 1:
                    last_sched_check = now_ts
                    run_scheduler_tick()
                self._cleanup()
                while len(self.running) < self.concurrency:
                    task = claim_next_task(self.worker_id)
                    if not task:
                        break
                    th = threading.Thread(target=_run_claimed, args=(task.id, self.worker_id, self._cleanup),
                                          daemon=True, name=f'task-{task.id}')
                    self.running[task.id] = th
                    th.start()
                    logger.info('worker %s 领取任务 #%s', self.worker_id, task.id)
                time.sleep(settings.WORKER_POLL_SECONDS)
            except KeyboardInterrupt:
                logger.info('Worker 收到中断，退出')
                pids = kill_registered_drivers()
                if pids:
                    logger.info('已强制清理驱动进程: %s', pids)
                break
            except Exception:
                logger.exception('Worker 主循环异常')
                time.sleep(2)


def run_scheduler_tick(now=None):
    """检查所有启用的定时计划，命中当前分钟则提交任务（同一计划同一分钟只提交一次）。"""
    now = now or timezone.localtime()
    minute_key = now.strftime('%Y%m%d%H%M')
    submitted = []
    plans = TestPlan.objects.filter(status='enabled', trigger_type='cron').select_related(
        'project', 'suite', 'env')
    for plan in plans:
        if not plan.cron_expr or not cron_match(plan.cron_expr, now):
            continue
        if not cache.add(f'scheduler:plan:{plan.id}:{minute_key}', 1, 120):
            continue
        try:
            from apps.tasks.services import submit_plan
            task = submit_plan(plan, plan.created_by, 'cron')
            submitted.append(task.id)
            logger.info('定时调度触发计划 %s(#%s) -> 任务 #%s', plan.name, plan.id, task.id)
        except BusinessError as exc:
            logger.warning('定时调度计划 %s(#%s) 跳过：%s', plan.name, plan.id, exc.detail)
        except Exception:
            logger.exception('定时调度计划 %s(#%s) 失败', plan.name, plan.id)
    return submitted
