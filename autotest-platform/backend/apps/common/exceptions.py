import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions as drf_exc
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


class BusinessError(APIException):
    """业务规则不满足时抛出，默认 400。"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = '业务处理失败'
    default_code = 'business_error'

    def __init__(self, detail=None, status_code=None):
        if status_code:
            self.status_code = status_code
        super().__init__(detail or self.default_detail)


def _first_error(errors):
    if isinstance(errors, dict):
        for key, val in errors.items():
            msg = _first_error(val)
            if msg:
                # detail / non_field_errors 是 DRF 惯例字段名，不是业务语义，不加前缀
                return msg if key in ('detail', 'non_field_errors') else f'{key}: {msg}'
        return ''
    if isinstance(errors, (list, tuple)):
        for item in errors:
            msg = _first_error(item)
            if msg:
                return msg
        return ''
    return str(errors)


def api_exception_handler(exc, context):
    if isinstance(exc, (DjangoPermissionDenied, Http404)):
        exc = drf_exc.PermissionDenied() if isinstance(exc, DjangoPermissionDenied) else drf_exc.NotFound()

    response = exception_handler(exc, context)
    if response is None:
        logger.exception('未处理异常: %s', exc)
        response = Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    status_code = response.status_code
    data = response.data

    if isinstance(exc, ValidationError):
        message = _first_error(data) or '参数校验失败'
        payload_data = data
    elif isinstance(exc, (drf_exc.AuthenticationFailed, drf_exc.NotAuthenticated)):
        message = _first_error(data) or '未登录或登录已失效'
        payload_data = None
    elif isinstance(exc, drf_exc.PermissionDenied):
        message = _first_error(data) or '无权限执行该操作'
        payload_data = None
    elif isinstance(exc, drf_exc.NotFound):
        message = _first_error(data) or '资源不存在'
        payload_data = None
    elif status_code >= 500:
        # 未处理异常：给出真实原因（类型 + 摘要），便于定位，完整堆栈已记录日志
        message = f'服务器内部错误：{type(exc).__name__}: {str(exc)[:200]}'
        payload_data = None
    else:
        message = _first_error(data) or '请求失败'
        payload_data = None

    response.data = {'code': status_code, 'message': message, 'data': payload_data}
    response._is_envelope = True
    return response
