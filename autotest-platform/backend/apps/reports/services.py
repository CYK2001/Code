"""报告生成、HTML/PDF 渲染、通知发送。"""
import base64
import html
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from apps.common.exceptions import BusinessError
from apps.reports.models import Report

logger = logging.getLogger('reports')

RESULT_LABEL = {'passed': '通过', 'failed': '失败', 'skipped': '跳过', 'error': '错误'}
RESULT_COLOR = {'passed': '#2e8b57', 'failed': '#c0392b', 'skipped': '#7f8c8d', 'error': '#d35400'}
TRIGGER_LABEL = {'manual': '手动执行', 'cron': '定时调度', 'debug': '用例调试'}


def generate_report(task):
    snapshot = task.snapshot or {}
    env_info = snapshot.get('env') or {}
    qs = task.case_results.prefetch_related('step_results').order_by('seq', 'id')
    cases = []
    failed_cases = []
    counts = {'total': task.total_cases, 'passed': task.passed_cases, 'failed': task.failed_cases,
              'skipped': task.skipped_cases, 'error': task.error_cases}
    counts['executed'] = max(counts['total'] - counts['skipped'], 0)
    counts['pass_rate'] = float(task.pass_rate or 0)

    for cr in qs:
        steps = list(cr.step_results.all().order_by('step_seq', 'id'))
        failed_step = None
        for st in steps:
            if st.result in ('failed', 'error'):
                failed_step = {
                    'seq': st.step_seq, 'description': st.description, 'operation': st.operation,
                    'result': st.result, 'error_msg': st.error_msg, 'log': st.log,
                    'screenshot': st.screenshot,
                }
                break
        steps_out = [{
            'seq': st.step_seq, 'description': st.description, 'operation': st.operation,
            'result': st.result, 'duration_ms': st.duration_ms, 'log': st.log,
            'error_msg': st.error_msg, 'screenshot': st.screenshot,
        } for st in steps]
        cases.append({
            'case_id': cr.case_id, 'case_code': cr.case_code, 'case_name': cr.case_name,
            'result': cr.result, 'duration_ms': cr.duration_ms, 'retry_no': cr.retry_no,
            'error_msg': cr.error_msg, 'step_count': len(steps),
            'failed_step_seq': failed_step['seq'] if failed_step else None,
            'steps': steps_out,
        })
        if cr.result in ('failed', 'error'):
            failed_cases.append({
                'case_id': cr.case_id, 'case_code': cr.case_code, 'case_name': cr.case_name,
                'result': cr.result, 'duration_ms': cr.duration_ms, 'retry_no': cr.retry_no,
                'error_msg': cr.error_msg, 'failed_step': failed_step,
            })

    summary = {
        'project': {'id': task.project_id, 'name': task.project.name, 'code': task.project.code},
        'task': {
            'id': task.id, 'name': task.name, 'trigger_type': task.trigger_type,
            'trigger_label': TRIGGER_LABEL.get(task.trigger_type, task.trigger_type),
            'created_by': task.created_by_name, 'worker_id': task.worker_id,
            'started_at': task.started_at.strftime('%Y-%m-%d %H:%M:%S') if task.started_at else '',
            'finished_at': task.finished_at.strftime('%Y-%m-%d %H:%M:%S') if task.finished_at else '',
            'duration_ms': task.duration_ms,
        },
        'env': {'name': env_info.get('name', ''), 'base_url': env_info.get('base_url', ''),
                'browser': env_info.get('browser', '')},
        'counts': counts,
        'pass_rate': float(task.pass_rate or 0),
        'failed_cases': failed_cases,
        'cases': cases,
    }
    finished = task.finished_at or timezone.now()
    report_no = f'R{timezone.localtime(finished):%Y%m%d}-{task.id:05d}'
    report, _ = Report.objects.update_or_create(
        task=task, defaults={'project_id': task.project_id, 'report_no': report_no,
                             'pass_rate': task.pass_rate or 0, 'summary': summary})
    if task.plan_id:
        pass
    return report


# --------------------------------------------------------------------------
# HTML 渲染
# --------------------------------------------------------------------------
def _media_abs_url(rel_path):
    """截图在平台上的绝对 URL：PDF 内点击缩略图跳转原图用。"""
    if not rel_path:
        return ''
    base = (getattr(settings, 'PUBLIC_BASE_URL', '') or 'http://127.0.0.1:8000').rstrip('/')
    return f"{base}/media/{str(rel_path).replace(os.sep, '/').replace(chr(92), '/')}"


def _img_data_uri(rel_path):
    if not rel_path:
        return ''
    full = os.path.join(settings.MEDIA_ROOT, str(rel_path).replace('/', os.sep))
    if not os.path.exists(full):
        return ''
    try:
        with open(full, 'rb') as f:
            data = base64.b64encode(f.read()).decode('ascii')
        return f'data:image/png;base64,{data}'
    except Exception:
        return ''


def _fmt_duration(ms):
    ms = int(ms or 0)
    if ms < 1000:
        return f'{ms} ms'
    seconds = ms / 1000.0
    if seconds < 60:
        return f'{seconds:.1f} s'
    return f'{int(seconds // 60)} 分 {int(seconds % 60)} 秒'


def render_report_html(task, report):
    s = report.summary or {}
    c = s.get('counts', {})
    e = html.escape
    t = s.get('task', {})
    env = s.get('env', {})
    proj = s.get('project', {})
    parts = [f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>测试报告 {e(report.report_no)}</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:"Microsoft YaHei","PingFang SC",Arial,sans-serif;color:#222;margin:0;background:#f5f7fa;font-size:13px}}
.wrap{{max-width:1000px;margin:0 auto;padding:28px 32px;background:#fff}}
h1{{font-size:24px;margin:0 0 4px;color:#1f2d3d}}
.sub{{color:#666;margin-bottom:18px}}
h2{{font-size:17px;margin:26px 0 10px;padding-left:10px;border-left:4px solid #2f6fb3;color:#1f2d3d}}
table{{width:100%;border-collapse:collapse;margin:8px 0 14px}}
th,td{{border:1px solid #d9dee5;padding:6px 8px;text-align:left;vertical-align:top;word-break:break-all}}
th{{background:#eef2f7;font-weight:600;white-space:nowrap}}
.meta td{{border:none;padding:3px 12px 3px 0}}
.cards{{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0}}
.card{{flex:1;min-width:110px;border:1px solid #d9dee5;border-radius:6px;padding:10px 12px;background:#fafbfd}}
.card .n{{font-size:22px;font-weight:700}}
.card .l{{color:#666;font-size:12px}}
.pass{{color:#2e8b57}} .fail{{color:#c0392b}} .skip{{color:#7f8c8d}} .err{{color:#d35400}}
.badge{{display:inline-block;padding:1px 8px;border-radius:10px;color:#fff;font-size:12px}}
.fail-box{{border:1px solid #f0c7c2;background:#fdf6f5;border-radius:6px;padding:12px 14px;margin:12px 0}}
.fail-box h3{{margin:0 0 6px;font-size:15px;color:#c0392b}}
.thumb{{width:200px;height:133px;object-fit:cover;border:1px solid #d9dee5;border-radius:3px;display:block;cursor:zoom-in}}
#lb{{display:none;position:fixed;inset:0;background:rgba(0,0,0,.82);z-index:9999;align-items:center;justify-content:center;cursor:zoom-out}}
#lb img{{max-width:94vw;max-height:94vh;border:4px solid #fff;border-radius:4px;box-shadow:0 8px 30px rgba(0,0,0,.5)}}
pre{{white-space:pre-wrap;word-break:break-all;margin:4px 0;font-family:Consolas,monospace;font-size:12px}}
.foot{{margin-top:28px;color:#888;font-size:12px;border-top:1px solid #e3e7ec;padding-top:10px}}
</style></head><body><div class="wrap">
<h1>自动化测试报告</h1>
<div class="sub">报告编号：{e(report.report_no)}　|　生成时间：{timezone.localtime(report.created_at):%Y-%m-%d %H:%M:%S}</div>
<h2>一、执行信息</h2>
<table class="meta">
<tr><td><b>项目：</b>{e(proj.get('code',''))} {e(proj.get('name',''))}</td><td><b>任务：</b>{e(t.get('name',''))}（#{t.get('id','')}）</td></tr>
<tr><td><b>测试环境：</b>{e(env.get('name',''))}　{e(env.get('base_url',''))}</td><td><b>触发方式：</b>{e(t.get('trigger_label',''))}</td></tr>
<tr><td><b>执行节点：</b>{e(t.get('worker_id',''))}</td><td><b>执行人：</b>{e(t.get('created_by','') or '-')}</td></tr>
<tr><td><b>开始时间：</b>{e(t.get('started_at',''))}</td><td><b>结束时间：</b>{e(t.get('finished_at',''))}</td></tr>
<tr><td><b>执行耗时：</b>{_fmt_duration(t.get('duration_ms', 0))}</td><td><b>浏览器：</b>{e(env.get('browser',''))}</td></tr>
</table>
<h2>二、执行摘要</h2>
<div class="cards">
<div class="card"><div class="n">{c.get('total',0)}</div><div class="l">用例总数</div></div>
<div class="card"><div class="n pass">{c.get('passed',0)}</div><div class="l">通过</div></div>
<div class="card"><div class="n fail">{c.get('failed',0)}</div><div class="l">失败</div></div>
<div class="card"><div class="n skip">{c.get('skipped',0)}</div><div class="l">跳过</div></div>
<div class="card"><div class="n err">{c.get('error',0)}</div><div class="l">错误</div></div>
<div class="card"><div class="n">{c.get('pass_rate',0)}%</div><div class="l">通过率</div></div>
</div>
<h2>三、用例执行结果</h2>
<table><thead><tr><th>序号</th><th>用例编号</th><th>用例名称</th><th>结果</th><th>耗时</th><th>重试</th><th>说明</th></tr></thead><tbody>''']
    if not s.get('cases'):
        parts.append('<tr><td colspan="7">无用例结果</td></tr>')
    for idx, case in enumerate(s.get('cases', []), start=1):
        color = RESULT_COLOR.get(case['result'], '#555')
        parts.append(
            f'<tr><td>{idx}</td><td>{e(case["case_code"])}</td><td>{e(case["case_name"])}</td>'
            f'<td><span class="badge" style="background:{color}">{e(RESULT_LABEL.get(case["result"], case["result"]))}</span></td>'
            f'<td>{_fmt_duration(case["duration_ms"])}</td><td>{case["retry_no"]}</td>'
            f'<td>{e((case["error_msg"] or "")[:200])}</td></tr>'
        )
    parts.append('</tbody></table>')

    # 四、用例步骤明细（含截图）：成功/失败步骤全部展示（实时读取任务数据，旧报告同样生效）
    parts.append('<h2>四、用例步骤明细（含截图）</h2>')
    parts.append('<p style="color:#888;font-size:12px;margin:4px 0 8px">提示：HTML 报告中点击截图可放大预览；导出 Word 后截图为图片对象，双击即可放大查看细节。</p>')
    shot_total = 0
    for cr in task.case_results.prefetch_related('step_results').order_by('seq', 'id'):
        sts = list(cr.step_results.all().order_by('step_seq', 'id'))
        if not sts:
            continue
        ccolor = RESULT_COLOR.get(cr.result, '#555')
        parts.append(f'<h3 style="margin:16px 0 6px;font-size:14px;color:#1f2d3d">{e(cr.case_code)}　{e(cr.case_name)}'
                     f'　<span class="badge" style="background:{ccolor}">{e(RESULT_LABEL.get(cr.result, cr.result))}</span></h3>')
        rows = []
        for st in sts:
            sc = RESULT_COLOR.get(st.result, '#555')
            uri = _img_data_uri(st.screenshot) if st.screenshot else ''
            if uri:
                shot_total += 1
                # HTML 导出：onclick 拦截走页内灯箱放大；PDF 打印：onclick 被忽略，
                # 保留 <a href> 为 PDF 链接注释，点击缩略图跳转平台原图
                abs_url = e(_media_abs_url(st.screenshot))
                onclick = e("lbShow(this.querySelector('img').src);return false")
                shot_cell = (f'<a href="{abs_url}" target="_blank" onclick="{onclick}">'
                             f'<img class="thumb" src="{uri}" alt="step {st.step_seq} screenshot"></a>')
            else:
                shot_cell = '<span style="color:#aaa">-</span>'
            rows.append(f'<tr><td>第 {st.step_seq} 步</td><td>{e(st.description or st.operation or "")}</td>'
                        f'<td><span class="badge" style="background:{sc}">{e(RESULT_LABEL.get(st.result, st.result))}</span></td>'
                        f'<td>{_fmt_duration(st.duration_ms)}</td><td>{e((st.log or "")[:200])}</td><td>{shot_cell}</td></tr>')
        parts.append('<table><thead><tr><th>步骤</th><th>操作/描述</th><th>结果</th><th>耗时</th><th>执行日志</th><th>截图</th></tr></thead><tbody>'
                     + ''.join(rows) + '</tbody></table>')
    if not shot_total:
        parts.append('<p>本次执行的步骤无截图。</p>')

    parts.append('<h2>五、失败用例详情</h2>')
    if not s.get('failed_cases'):
        parts.append('<p>本次执行无失败用例。</p>')
    for fc in s.get('failed_cases', []):
        fs = fc.get('failed_step') or {}
        parts.append(f'<div class="fail-box"><h3>{e(fc["case_code"])}　{e(fc["case_name"])}</h3>')
        parts.append(f'<div>错误信息：<b class="fail">{e(fc.get("error_msg", "")[:500])}</b>'
                     f'　（耗时 {_fmt_duration(fc.get("duration_ms", 0))}，重试 {fc.get("retry_no", 0)} 次）</div>')
        if fs:
            parts.append('<table><thead><tr><th>失败步骤</th><th>操作</th><th>步骤描述</th><th>错误信息</th></tr></thead><tbody>'
                         f'<tr><td>第 {fs.get("seq")} 步</td><td>{e(fs.get("operation", ""))}</td>'
                         f'<td>{e(fs.get("description", ""))}</td><td>{e((fs.get("error_msg") or "")[:500])}</td></tr>'
                         '</tbody></table>')
        parts.append('</div>')
    parts.append(f'<div class="foot">本报告由自动化测试平台自动生成 · {e(report.report_no)} · '
                 f'{timezone.localtime():%Y-%m-%d %H:%M:%S}</div></div>')
    # 灯箱放大层 + 脚本（普通字符串拼接，避免 f-string 转义 JS 花括号）
    parts.append('''
<div id="lb"><img id="lbimg" alt="preview"></div>
<script>
function lbShow(src){
  document.getElementById('lbimg').src = src;
  document.getElementById('lb').style.display = 'flex';
}
document.getElementById('lb').addEventListener('click', function(){
  this.style.display = 'none';
  document.getElementById('lbimg').src = '';
});
document.addEventListener('keydown', function(ev){
  if(ev.key === 'Escape'){
    document.getElementById('lb').style.display = 'none';
    document.getElementById('lbimg').src = '';
  }
});
</script></body></html>''')
    return ''.join(parts)


def export_project_bundle(project):
    """导出项目报告文档集 ZIP：index.html 总体报告（含任务汇总，点击跳转）+ 每任务子报告 HTML。"""
    import io
    import zipfile

    from apps.tasks.models import Task

    reports = list(
        Report.objects.filter(task__project=project, task__status=Task.STATUS_DONE)
        .select_related('task').order_by('-task__id')
    )
    if not reports:
        raise BusinessError('该项目暂无已完成的任务报告，请先执行任务生成报告')

    # 去重：运行相同用例集的任务只保留最新一次执行（reports 已按任务 ID 倒序，先到先留）
    seen_case_sets = set()
    deduped, dup_count = [], 0
    for rep in reports:
        case_ids = tuple(sorted({
            c.get('id') for c in ((rep.task.snapshot or {}).get('cases') or [])
            if isinstance(c, dict) and c.get('id') is not None
        }))
        if case_ids and case_ids in seen_case_sets:
            dup_count += 1
            continue
        if case_ids:
            seen_case_sets.add(case_ids)
        deduped.append(rep)
    reports = deduped

    e = html.escape
    total_cases = passed_cases = failed_cases = 0
    total_duration = 0
    for rep in reports:
        c = (rep.summary or {}).get('counts', {})
        total_cases += int(c.get('total', 0) or 0)
        passed_cases += int(c.get('passed', 0) or 0)
        failed_cases += int(c.get('failed', 0) or 0)
        total_duration += int(rep.task.duration_ms or 0)
    pass_rate = round(passed_cases / total_cases * 100, 1) if total_cases else 0
    rate_color = '#2e8b57' if pass_rate >= 90 else ('#d48a00' if pass_rate >= 60 else '#c0392b')

    rows = []
    _trigger_labels = {'manual': '手动执行', 'cron': '定时调度', 'debug': '用例调试'}
    for rep in reports:
        task = rep.task
        c = (rep.summary or {}).get('counts', {})
        trigger = _trigger_labels.get(task.trigger_type, task.trigger_type)
        rows.append(f'<tr>'
                    f'<td>#{task.id}</td>'
                    f'<td><a class="task-link" href="report_task_{task.id}.html">{e(task.name)}</a></td>'
                    f'<td>{e(trigger)}</td>'
                    f'<td>{c.get("total", 0)} / <span style="color:#2e8b57">{c.get("passed", 0)}</span> / '
                    f'<span style="color:#c0392b">{c.get("failed", 0)}</span></td>'
                    f'<td>{c.get("pass_rate", 0)}%</td>'
                    f'<td>{_fmt_duration(task.duration_ms)}</td>'
                    f'<td>{timezone.localtime(task.finished_at):%Y-%m-%d %H:%M} </td>'
                    f'<td><a class="task-link" href="report_task_{task.id}.html">查看子报告</a></td>'
                    f'</tr>')

    back_css = 'position:fixed;top:10px;right:14px;z-index:9999;background:#2f6fb3;color:#fff;padding:5px 12px;border-radius:4px;text-decoration:none;font-size:13px'
    back_link = f'<a href="index.html" style="{back_css}">← 返回总体报告</a>'

    index_html = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{e(project.name)} 测试报告集</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:"Microsoft YaHei","PingFang SC",Arial,sans-serif;color:#222;margin:0;background:#f5f7fa;font-size:13px}}
.wrap{{max-width:1000px;margin:0 auto;padding:28px 32px;background:#fff}}
h1{{font-size:24px;margin:0 0 4px;color:#1f2d3d}}
.sub{{color:#666;margin-bottom:18px}}
h2{{font-size:17px;margin:26px 0 10px;padding-left:10px;border-left:4px solid #2f6fb3;color:#1f2d3d}}
table{{width:100%;border-collapse:collapse;margin:8px 0 14px}}
th,td{{border:1px solid #d9dee5;padding:6px 8px;text-align:left;vertical-align:top;word-break:break-all}}
th{{background:#eef2f7;font-weight:600;white-space:nowrap}}
.cards{{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0}}
.card{{flex:1;min-width:110px;border:1px solid #d9dee5;border-radius:6px;padding:10px 12px;background:#fafbfd}}
.card .n{{font-size:22px;font-weight:700}}
.card .l{{color:#666;font-size:12px}}
a.task-link{{color:#2f6fb3;text-decoration:none}}
a.task-link:hover{{text-decoration:underline}}
.foot{{color:#999;font-size:12px;margin-top:18px}}
</style></head><body><div class="wrap">
<h1>{e(project.name)} · 测试报告集</h1>
<div class="sub">项目：{e(project.name)}（编码 {e(project.code)}） · 生成时间：{timezone.localtime():%Y-%m-%d %H:%M:%S} · 包含 {len(reports)} 个任务的报告{'（已按用例集去重：相同用例仅保留最新一次执行，剔除 ' + str(dup_count) + ' 个历史重复任务）' if dup_count else ''}</div>
<h2>一、执行总览</h2>
<div class="cards">
  <div class="card"><div class="n">{len(reports)}</div><div class="l">完成任务数</div></div>
  <div class="card"><div class="n">{total_cases}</div><div class="l">用例执行总数</div></div>
  <div class="card"><div class="n" style="color:#2e8b57">{passed_cases}</div><div class="l">通过</div></div>
  <div class="card"><div class="n" style="color:#c0392b">{failed_cases}</div><div class="l">失败</div></div>
  <div class="card"><div class="n" style="color:{rate_color}">{pass_rate}%</div><div class="l">总体通过率</div></div>
  <div class="card"><div class="n">{_fmt_duration(total_duration)}</div><div class="l">累计执行耗时</div></div>
</div>
<h2>二、任务报告明细（点击任务名查看子报告）</h2>
<table><thead><tr><th>任务ID</th><th>任务名称</th><th>触发方式</th><th>用例(总/过/败)</th><th>通过率</th><th>耗时</th><th>结束时间</th><th>子报告</th></tr></thead>
<tbody>
{''.join(rows)}
</tbody></table>
<div class="foot">本报告集由自动化测试平台自动导出 · 解压后双击 index.html 即可离线查看；点击任务进入对应子报告（含步骤截图，可点击放大）。</div>
</div></body></html>'''

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('index.html', index_html)
        for rep in reports:
            html_str = render_report_html(rep.task, rep)
            # 注入固定定位的返回总体报告链接
            html_str = html_str.replace('<body><div class="wrap">', f'<body>{back_link}<div class="wrap">', 1)
            zf.writestr(f'report_task_{rep.task.id}.html', html_str)
    filename = f'报告集_{project.name}_{timezone.localtime():%Y%m%d_%H%M}.zip'
    return buf.getvalue(), filename


def export_report_docx(task, report):
    """导出 Word 报告：截图为独立图片对象，双击即可放大、可二次编辑。"""
    from io import BytesIO
    from docx import Document
    from docx.shared import Pt, Inches, RGBColor
    from docx.oxml.ns import qn

    s = report.summary or {}
    c = s.get('counts', {})
    t = s.get('task', {})
    env = s.get('env', {})
    proj = s.get('project', {})

    doc = Document()
    style = doc.styles['Normal']
    style.font.name = '微软雅黑'
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

    def _cn(run, size=None, bold=None, color=None):
        run.font.name = '微软雅黑'
        run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
        if size:
            run.font.size = Pt(size)
        if bold is not None:
            run.font.bold = bold
        if color:
            run.font.color.rgb = RGBColor.from_string(color)
        return run

    def add_h(text, level=1):
        h = doc.add_heading('', level=level)
        r = h.add_run(text)
        r.font.name = '微软雅黑'
        r._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
        r.font.size = Pt(16 - level * 2)
        r.font.color.rgb = RGBColor(0x1F, 0x2D, 0x3D)
        return h

    def fill_table(tb, rows, header=True, size=9.5):
        for i, row in enumerate(rows):
            cells = tb.add_row().cells
            for j, val in enumerate(row):
                run = cells[j].paragraphs[0].add_run('' if val is None else str(val))
                _cn(run, size=size, bold=(header and i == 0))

    def grid(rows, header=True, size=9.5):
        tb = doc.add_table(rows=0, cols=len(rows[0]))
        tb.style = 'Table Grid'
        fill_table(tb, rows, header=header, size=size)
        return tb

    def img_path(rel_path):
        if not rel_path:
            return ''
        full = os.path.join(settings.MEDIA_ROOT, str(rel_path).replace('/', os.sep))
        return full if os.path.exists(full) else ''

    # 标题
    add_h('自动化测试报告', level=0)
    sub = doc.add_paragraph()
    _cn(sub.add_run(f'报告编号：{report.report_no}　|　生成时间：{timezone.localtime(report.created_at):%Y-%m-%d %H:%M:%S}'),
        size=9, color='666666')

    # 一、执行信息
    add_h('一、执行信息')
    grid([
        ['项目', f"{proj.get('code', '')} {proj.get('name', '')}", '任务', f"{t.get('name', '')}（#{t.get('id', '')}）"],
        ['测试环境', f"{env.get('name', '')} {env.get('base_url', '')}", '触发方式', t.get('trigger_label', '')],
        ['执行节点', t.get('worker_id', ''), '执行人', t.get('created_by', '') or '-'],
        ['开始时间', t.get('started_at', ''), '结束时间', t.get('finished_at', '')],
        ['执行耗时', _fmt_duration(t.get('duration_ms', 0)), '浏览器', env.get('browser', '')],
    ], header=False)

    # 二、执行摘要
    add_h('二、执行摘要')
    grid([
        ['用例总数', '通过', '失败', '跳过', '错误', '通过率'],
        [c.get('total', 0), c.get('passed', 0), c.get('failed', 0), c.get('skipped', 0),
         c.get('error', 0), f"{c.get('pass_rate', 0)}%"],
    ])

    # 三、用例执行结果
    add_h('三、用例执行结果')
    rows = [['序号', '用例编号', '用例名称', '结果', '耗时', '重试', '说明']]
    for idx, case in enumerate(s.get('cases', []), start=1):
        rows.append([idx, case['case_code'], case['case_name'],
                     RESULT_LABEL.get(case['result'], case['result']),
                     _fmt_duration(case['duration_ms']), case['retry_no'],
                     (case.get('error_msg') or '')[:100]])
    if len(rows) == 1:
        rows.append(['-', '-', '-', '-', '-', '-', '无用例结果'])
    grid(rows)

    # 四、用例步骤明细（含截图）：实时读任务数据，旧报告同样生效
    add_h('四、用例步骤明细（含截图）')
    doc.add_paragraph()
    _cn(doc.paragraphs[-1].add_run('提示：截图为 Word 图片对象，双击即可放大查看细节。'), size=9, color='888888')
    shot_total = 0
    for cr in task.case_results.prefetch_related('step_results').order_by('seq', 'id'):
        sts = list(cr.step_results.all().order_by('step_seq', 'id'))
        if not sts:
            continue
        cp = doc.add_paragraph()
        _cn(cp.add_run(f'{cr.case_code}　{cr.case_name}　【{RESULT_LABEL.get(cr.result, cr.result)}】'),
            size=10.5, bold=True, color=RESULT_COLOR.get(cr.result, '555555').lstrip('#').upper())
        tb = doc.add_table(rows=0, cols=6)
        tb.style = 'Table Grid'
        fill_table(tb, [['步骤', '操作/描述', '结果', '耗时', '执行日志', '截图']])
        for st in sts:
            cells = tb.add_row().cells
            texts = [f'第 {st.step_seq} 步', st.description or st.operation or '',
                     RESULT_LABEL.get(st.result, st.result), _fmt_duration(st.duration_ms),
                     (st.log or '')[:200], '']
            for j, val in enumerate(texts):
                run = cells[j].paragraphs[0].add_run(val)
                _cn(run, size=9.5)
            path = img_path(st.screenshot)
            if path:
                try:
                    cells[5].paragraphs[0].add_run().add_picture(path, width=Inches(2.2))
                    shot_total += 1
                except Exception:
                    _cn(cells[5].paragraphs[0].add_run('（图片缺失）'), size=9, color='c0392b')
        doc.add_paragraph()
    if not shot_total:
        _cn(doc.add_paragraph().add_run('本次执行的步骤无截图。'), size=9.5, color='7f8c8d')

    # 五、失败用例详情
    add_h('五、失败用例详情')
    failed = s.get('failed_cases', [])
    if not failed:
        _cn(doc.add_paragraph().add_run('本次执行无失败用例。'), size=9.5, color='7f8c8d')
    for fc in failed:
        fs = fc.get('failed_step') or {}
        fp = doc.add_paragraph()
        _cn(fp.add_run(f'{fc["case_code"]}　{fc["case_name"]}'), size=10.5, bold=True, color='C0392B')
        ep = doc.add_paragraph()
        _cn(ep.add_run(f'错误信息：{fc.get("error_msg", "")[:500]}'), size=9.5, color='C0392B')
        if fs:
            grid([['失败步骤', '操作', '步骤描述', '错误信息'],
                  [f'第 {fs.get("seq")} 步', fs.get('operation', ''), fs.get('description', ''),
                   (fs.get('error_msg') or '')[:200]]])

    foot = doc.add_paragraph()
    _cn(foot.add_run(f'本报告由自动化测试平台自动生成 · {report.report_no} · {timezone.localtime():%Y-%m-%d %H:%M:%S}'),
        size=8.5, color='888888')

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _find_browser():
    candidates = [
        os.environ.get('BROWSER_PDF_PATH', ''),
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
        r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        '/usr/bin/microsoft-edge', '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser',
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return ''


def export_report_pdf(task, report):
    from apps.common.exceptions import BusinessError
    exe = _find_browser()
    if not exe:
        raise BusinessError('未找到可用于导出 PDF 的浏览器（Edge/Chrome）')
    html_str = render_report_html(task, report)
    tmpdir = tempfile.mkdtemp(prefix='rptpdf_')
    try:
        html_path = os.path.join(tmpdir, 'report.html')
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(html_str)
        pdf_path = os.path.join(tmpdir, 'report.pdf')
        profile = os.path.join(tmpdir, 'profile')
        cmd = [exe, '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
               f'--user-data-dir={profile}', '--no-pdf-header-footer', '--print-to-pdf-no-header',
               f'--print-to-pdf={pdf_path}', Path(html_path).as_uri()]
        subprocess.run(cmd, timeout=90, capture_output=True)
        if not os.path.exists(pdf_path) or os.path.getsize(pdf_path) == 0:
            raise BusinessError('PDF 生成失败，请稍后重试或联系管理员')
        with open(pdf_path, 'rb') as f:
            return f.read()
    except subprocess.TimeoutExpired:
        raise BusinessError('PDF 生成超时，请稍后重试')
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# --------------------------------------------------------------------------
# 通知
# --------------------------------------------------------------------------
def _norm_recipients(val):
    if not val:
        return []
    if isinstance(val, str):
        return [x.strip() for x in val.replace(';', ',').split(',') if x.strip()]
    if isinstance(val, (list, tuple)):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, dict):
        return _norm_recipients(val.get('to') or val.get('recipients'))
    return []


def get_email_config():
    """系统级发件邮箱配置（管理员在 系统管理→邮件设置 维护，存 sys_config 表）。"""
    from apps.accounts.models import SystemConfig
    from apps.common.utils import decrypt_text
    return {
        'host': SystemConfig.get('email_host', ''),
        'port': SystemConfig.get('email_port', ''),
        'use_ssl': SystemConfig.get('email_use_ssl', 'true').lower() != 'false',
        'user': SystemConfig.get('email_user', ''),
        'password': decrypt_text(SystemConfig.get('email_password', '')),
        'from_name': SystemConfig.get('email_from_name', ''),
        'from_email': SystemConfig.get('email_from', ''),
    }


def save_email_config(data):
    """保存系统级发件邮箱配置；password 为空表示不修改。"""
    from apps.accounts.models import SystemConfig
    from apps.common.utils import encrypt_text
    mapping = {
        'host': 'email_host', 'port': 'email_port', 'use_ssl': 'email_use_ssl',
        'user': 'email_user', 'from_name': 'email_from_name', 'from_email': 'email_from',
    }
    for field, key in mapping.items():
        if field in data:
            val = data.get(field)
            SystemConfig.set(key, str(val).strip() if not isinstance(val, bool) else ('true' if val else 'false'))
    pwd = (data.get('password') or '').strip()
    if pwd:
        SystemConfig.set('email_password', encrypt_text(pwd))


def send_email_message(subject, body, recipients, html_body=None, attachments=None):
    """按系统设置发送邮件；数据库未配置时回落 settings（.env）。返回 (ok, detail)。
    使用原始 smtplib 构造：外层 multipart/mixed，内层 multipart/alternative（纯文本 + HTML），
    可携带附件（filename, bytes, mime) 列表——实测该形态投递可达率最高，Django EmailMessage 形态容易被网关静默丢弃。"""
    cfg = get_email_config()
    host = cfg.get('host') or settings.EMAIL_HOST
    if not host:
        return False, '未配置发件邮箱：请到 系统管理 → 邮件设置 填写 SMTP 信息'
    import smtplib
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    from email.mime.application import MIMEApplication
    from email.utils import formataddr, formatdate
    try:
        user = cfg.get('user') or settings.EMAIL_HOST_USER
        password = cfg.get('password') or settings.EMAIL_HOST_PASSWORD
        addr = cfg.get('from_email') or user
        port = int(cfg.get('port') or settings.EMAIL_PORT or 465)
        use_ssl = cfg['use_ssl'] if cfg.get('host') else getattr(settings, 'EMAIL_USE_SSL', True)
        msg = MIMEMultipart('mixed')
        msg['Subject'] = subject
        msg['From'] = formataddr((_from_name(), addr))
        msg['To'] = ', '.join(recipients)
        msg['Date'] = formatdate()
        alt = MIMEMultipart('alternative')
        alt.attach(MIMEText(body, 'plain', 'utf-8'))
        alt.attach(MIMEText(html_body or f'<div style="font-family:Microsoft YaHei;font-size:14px">'
                            f'{body}</div>', 'html', 'utf-8'))
        msg.attach(alt)
        for fname, data, mime in (attachments or []):
            part = MIMEApplication(data)
            part.add_header('Content-Disposition', 'attachment',
                            filename=('utf-8', '', fname))
            part.add_header('Content-Type', mime, name=('utf-8', '', fname))
            msg.attach(part)
        if use_ssl:
            s = smtplib.SMTP_SSL(host, port, timeout=300)  # 大附件（20MB+）上传需较长 socket 超时
        else:
            s = smtplib.SMTP(host, port, timeout=300)
            s.starttls()
        with s:
            s.login(user, password)
            s.sendmail(user, recipients, msg.as_string())
        return True, '发送成功'
    except Exception as exc:
        return False, str(exc)[:300]


def _from_name():
    try:
        from apps.accounts.models import SystemConfig
        return SystemConfig.get('email_from_name', '') or '自动化测试平台'
    except Exception:
        return '自动化测试平台'


def _post_json(url, payload):
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(url, data=data, method='POST',
                                 headers={'Content-Type': 'application/json; charset=utf-8'})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status


def _resolve_notify_cfg(task):
    """计划通知配置：任务快照优先，无快照时回落计划表。"""
    snapshot = task.snapshot or {}
    cfg = (snapshot.get('meta') or {}).get('notify_config') or {}
    if not cfg and task.plan_id:
        from apps.projects.models import TestPlan
        plan = TestPlan.objects.filter(id=task.plan_id).first()
        cfg = (plan.notify_config if plan else None) or {}
    return cfg


def _task_email_recipients(task, cfg):
    """合并计划通知配置与项目级收件邮箱（去重）。返回 (recipients, email_enabled, project_emails)。"""
    email_cfg = cfg.get('email')
    recipients = _norm_recipients(email_cfg if not isinstance(email_cfg, dict) else email_cfg.get('to') or email_cfg.get('recipients'))
    project_emails = _norm_recipients(getattr(task.project, 'notify_emails', ''))
    recipients += [x for x in project_emails if x not in recipients]
    email_enabled = True if not isinstance(email_cfg, dict) else bool(email_cfg.get('enabled', True))
    return recipients, email_enabled, project_emails


def _task_email_content(task, report):
    """构建通知邮件的纯文本/HTML 正文及自包含 HTML 报告附件（超 45MB 自动放弃附件）。"""
    counts = {}
    if report:
        counts = (report.summary or {}).get('counts', {})
    subject = f'[自动化测试平台] 任务「{task.name}」执行{ "异常" if task.status == "error" else "完成" }'
    lines = [
        f'任务：{task.name}（#{task.id}）',
        f'项目：{task.project.name}',
        f'状态：{task.get_status_display()}',
    ]
    if counts:
        lines.append(f"用例：总数 {counts.get('total', 0)}，通过 {counts.get('passed', 0)}，失败 {counts.get('failed', 0)}，"
                     f"跳过 {counts.get('skipped', 0)}，错误 {counts.get('error', 0)}，通过率 {counts.get('pass_rate', 0)}%")
    if task.error_msg:
        lines.append(f'异常信息：{task.error_msg[:300]}')
    # 渲染自包含 HTML 报告（截图 base64 内嵌），作为邮件附件随邮件发出
    # 阈值 45MB：QQ/163 等邮箱普通附件上限 50MB，留余量（典型报告 20-25MB）
    report_html_bytes = None
    if report:
        try:
            max_mb = 45
            report_html_bytes = render_report_html(report.task, report).encode('utf-8')
            if len(report_html_bytes) > max_mb * 1024 * 1024:
                report_html_bytes = None
        except Exception:
            report_html_bytes = None
    body = '\n'.join(lines)

    # HTML 正文：任务结果卡片，规范形态可降低被邮箱反垃圾拦截的概率
    e = html.escape
    status_label = '执行异常' if task.status == 'error' else '执行完成'
    rate = counts.get('pass_rate', 0) if counts else 0
    rate_color = '#2e8b57' if rate >= 90 else ('#d48a00' if rate >= 60 else '#c0392b')
    # 用例明细表：每行一条用例（步骤统计）+ html 报告入口
    _rcolor = {'passed': '#2e8b57', 'failed': '#c0392b', 'skipped': '#8a8a8a', 'error': '#d48a00'}
    _rlabel = {'passed': '通过', 'failed': '失败', 'skipped': '跳过', 'error': '错误'}
    case_rows = []
    if report:
        for cr in task.case_results.prefetch_related('step_results'):
            sc = {'passed': 0, 'failed': 0, 'skipped': 0, 'error': 0}
            for sr in cr.step_results.all():
                sc[sr.result] = sc.get(sr.result, 0) + 1
            stotal = sum(sc.values())
            name = f'{e(cr.case_code)} {e(cr.case_name)}'.strip() or f'用例#{cr.id}'
            case_rows.append(
                '<tr>'
                f'<td style="padding:4px 10px;border:1px solid #d9dee5;text-align:left">{name}</td>'
                f'<td style="padding:4px 8px;border:1px solid #d9dee5;text-align:center">{stotal}</td>'
                f'<td style="padding:4px 8px;border:1px solid #d9dee5;text-align:center;color:#2e8b57">{sc["passed"]}</td>'
                f'<td style="padding:4px 8px;border:1px solid #d9dee5;text-align:center;color:#c0392b">{sc["failed"]}</td>'
                f'<td style="padding:4px 8px;border:1px solid #d9dee5;text-align:center">{sc["skipped"]}</td>'
                f'<td style="padding:4px 8px;border:1px solid #d9dee5;text-align:center;color:#d48a00">{sc["error"]}</td>'
                f'<td style="padding:4px 8px;border:1px solid #d9dee5;text-align:center;'
                f'color:{_rcolor.get(cr.result, "#333")}">{_rlabel.get(cr.result, cr.result)}</td></tr>')
    case_table = ''
    if case_rows:
        th = 'padding:4px 10px;border:1px solid #d9dee5;background:#eef2f7;text-align:center'
        case_table = ('<table style="border-collapse:collapse;font-size:13px;margin:10px 0;width:100%">'
                      '<tr>'
                      f'<th align="left" style="{th}">用例名称</th>'
                      f'<th style="{th}">步骤数</th><th style="{th}">步骤通过</th><th style="{th}">步骤失败</th>'
                      f'<th style="{th}">步骤跳过</th><th style="{th}">步骤错误</th><th style="{th}">用例结果</th>'
                      f'</tr>' + ''.join(case_rows) + '</table>')
    html_lines = [f'''<div style="font-family:'Microsoft YaHei',Arial,sans-serif;font-size:14px;color:#222;max-width:720px">
<p style="margin:0 0 10px">任务 <b>「{e(task.name)}」</b>（#{task.id}）{e(status_label)}。</p>
<p style="margin:0 0 6px">项目：{e(task.project.name)}　状态：{e(task.get_status_display())}</p>
<p style="margin:6px 0">通过率：<b style="color:{rate_color}">{rate}%</b></p>{case_table}''']
    if task.error_msg:
        html_lines.append(f'<p style="color:#c0392b;margin:6px 0">异常信息：{e(task.error_msg[:300])}</p>')
    html_lines.append('<p style="color:#999;font-size:12px;margin-top:14px">本邮件由自动化测试平台自动发送，请勿直接回复。</p></div>')
    html_body = ''.join(html_lines)
    return subject, body, html_body, report_html_bytes


def send_task_email(task, report, content=None):
    """发送任务通知邮件。任务结束时由 send_notifications 自动调用；
    任务操作「重发邮件」复用同一入口（收件人按当前计划/项目配置重新计算）。
    content 为 send_notifications 预构建的 (subject, body, html_body, report_html_bytes)，避免重复渲染报告。
    返回 (ok, detail, recipients)。"""
    cfg = _resolve_notify_cfg(task)
    recipients, email_enabled, _ = _task_email_recipients(task, cfg)
    if not recipients:
        return False, '未配置收件邮箱：请在测试计划通知配置或项目设置中填写收件邮箱', []
    if not email_enabled:
        return False, '计划通知配置已禁用邮件通知', []
    subject, body, html_body, report_html_bytes = content or _task_email_content(task, report)
    # HTML 报告随邮件附上：收件人无需访问平台（不同网络/局域网也能看），离线可打开
    attachments = []
    if report_html_bytes:
        attachments.append((f'测试报告_{report.report_no}.html', report_html_bytes, 'text/html'))
    ok, detail = send_email_message(subject, body, recipients, html_body=html_body, attachments=attachments)
    if not ok:
        logger.warning('邮件通知发送失败 task=%s: %s', task.id, detail)
    return ok, detail, recipients


def send_notifications(task, report):
    cfg = _resolve_notify_cfg(task)
    # 项目级接收邮箱：任务（非调试）结束时无论有无计划配置都通知
    project_emails = _norm_recipients(getattr(task.project, 'notify_emails', ''))
    if not cfg and not project_emails:
        return
    if not cfg and task.trigger_type == 'debug':
        return  # 调试任务不按项目收件人发信，避免刷屏
    subject, body, html_body, report_html_bytes = _task_email_content(task, report)
    results = {'email': 'skipped', 'webhook': 'skipped'}
    recipients, email_enabled, _ = _task_email_recipients(task, cfg)
    if recipients and email_enabled:
        ok, detail, _ = send_task_email(task, report, content=(subject, body, html_body, report_html_bytes))
        results['email'] = detail if ok else f'failed: {detail}'
        results['email_recipients'] = '、'.join(recipients)

    webhook_cfg = cfg.get('webhook')
    url = webhook_cfg.get('url') if isinstance(webhook_cfg, dict) else webhook_cfg
    webhook_enabled = True if not isinstance(webhook_cfg, dict) else bool(webhook_cfg.get('enabled', True))
    if url and webhook_enabled:
        payload = {
            'event': 'task_finished', 'task_id': task.id, 'task_name': task.name,
            'project_id': task.project_id, 'project_name': task.project.name,
            'status': task.status, 'pass_rate': float(task.pass_rate or 0),
            'total_cases': task.total_cases, 'passed_cases': task.passed_cases,
            'failed_cases': task.failed_cases, 'skipped_cases': task.skipped_cases,
            'error_cases': task.error_cases,
            'report_id': report.id if report else None,
            'report_no': report.report_no if report else None,
            'summary': body,
        }
        ok = False
        last_err = ''
        for attempt in range(2):
            try:
                _post_json(url, payload)
                ok = True
                break
            except Exception as exc:
                last_err = str(exc)
                time.sleep(0.5)
        results['webhook'] = 'success' if ok else f'failed: {last_err}'
        if not ok:
            logger.warning('Webhook 通知失败 task=%s: %s', task.id, last_err)

    if report:
        summary = dict(report.summary or {})
        summary['notify'] = results
        report.summary = summary
        report.save(update_fields=['summary'])
