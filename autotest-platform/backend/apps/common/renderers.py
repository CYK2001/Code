from rest_framework.renderers import JSONRenderer


def _import_failed_message(data):
    """从导入类响应的 failed 明细中汇总出可读的失败原因。"""
    failed = data.get('failed') or []
    if not isinstance(failed, list) or not failed:
        return ''
    parts = []
    for f in failed[:3]:
        if not isinstance(f, dict):
            continue
        who = f.get('code') or (f"第 {f.get('row')} 行" if f.get('row') else '未知用例')
        reason = f.get('reason') or '原因未明确'
        parts.append(f'{who}: {reason}')
    if not parts:
        return ''
    more = f' 等共 {len(failed)} 条失败' if len(failed) > 3 else ''
    return '导入失败：' + '；'.join(parts) + more + '（完整失败明细见返回数据）'


class ApiJSONRenderer(JSONRenderer):
    """统一响应包装：{code, message, data}。

    异常处理函数返回的响应带 _is_envelope 标记，直接透传；
    其余普通响应包装为 code=0 的成功结构；非 2xx 尽量给出准确的错误信息。
    """

    def render(self, data, accepted_media_type=None, renderer_context=None):
        response = (renderer_context or {}).get('response')
        if response is None or getattr(response, '_is_envelope', False):
            return super().render(data, accepted_media_type, renderer_context)
        status_code = response.status_code
        if 200 <= status_code < 300:
            payload = {'code': 0, 'message': 'success', 'data': data}
            return super().render(payload, accepted_media_type, renderer_context)
        message = ''
        if isinstance(data, dict):
            message = str(data.get('message') or data.get('detail') or '')
            if not message:
                message = _import_failed_message(data)
        payload = {'code': status_code, 'message': message or '请求失败（服务器未返回具体原因）', 'data': data}
        return super().render(payload, accepted_media_type, renderer_context)
