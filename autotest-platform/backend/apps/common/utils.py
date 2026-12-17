"""通用工具：客户端 IP、操作审计、敏感字段加解密、导出响应等。"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.common.exceptions import BusinessError
from apps.common.permissions import HasPermCode


def client_ip(request):
    if request is None:
        return ''
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


def log_operation(request, module, action, target='', detail=''):
    """写操作审计日志。写入失败不影响业务主流程。"""
    from apps.accounts.models import OperationLog
    try:
        user = getattr(request, 'user', None)
        OperationLog.objects.create(
            user=user if (user and getattr(user, 'is_authenticated', False)) else None,
            username=getattr(user, 'username', '') if user else '',
            module=module,
            action=action,
            target=str(target)[:200],
            detail=str(detail)[:4000],
            ip=client_ip(request),
        )
    except Exception:  # pragma: no cover - 日志失败不阻断业务
        pass


def log_login(username, request, success, message='', user=None):
    from apps.accounts.models import LoginLog
    try:
        LoginLog.objects.create(
            user=user, username=username, ip=client_ip(request),
            success=success, message=message[:200],
        )
    except Exception:  # pragma: no cover
        pass


# ---------------- 敏感字段加密（Fernet，密钥由 SECRET_KEY 派生） ----------------

def _fernet():
    digest = hashlib.sha256(settings.SECRET_KEY.encode('utf-8')).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_text(plain):
    if not plain:
        return ''
    return _fernet().encrypt(str(plain).encode('utf-8')).decode('utf-8')


def decrypt_text(cipher):
    if not cipher:
        return ''
    try:
        return _fernet().decrypt(str(cipher).encode('utf-8')).decode('utf-8')
    except (InvalidToken, ValueError):
        return ''


def mask_secret(value):
    """脱敏展示：保留前后 1 位。"""
    if not value:
        return ''
    text = str(value)
    if len(text) <= 2:
        return '*' * len(text)
    return text[0] + '*' * (len(text) - 2) + text[-1]


def now():
    return timezone.now()


def build_download_response(content, filename, content_type):
    resp = HttpResponse(content, content_type=content_type)
    from urllib.parse import quote
    resp['Content-Disposition'] = f"attachment; filename*=UTF-8''{quote(filename)}"
    resp['Access-Control-Expose-Headers'] = 'Content-Disposition'
    return resp


class BaseAPIView(APIView):
    """按 perm_code 鉴权的 APIView 基类，未设置 perm_code 默认拒绝。"""

    perm_code = None

    def get_permissions(self):
        code = self.perm_code(self) if callable(self.perm_code) else self.perm_code
        return [IsAuthenticated(), HasPermCode(code)]


class BaseModelViewSetMixin:
    """ViewSet 权限映射：perm_map 里的 action 才放行，未配置的 action 默认拒绝。"""

    perm_map = {}

    def get_required_perm_code(self):
        action = getattr(self, 'action', None)
        code = self.perm_map.get(action)
        if code is None and action in ('partial_update',):
            code = self.perm_map.get('update')
        return code

    def get_permissions(self):
        code = self.get_required_perm_code()
        if code is None:
            # 明确拒绝未登记的 action，防止遗漏鉴权
            raise BusinessError('该操作未配置权限点，已拒绝', status_code=403)
        return [IsAuthenticated(), HasPermCode(code)]

    def perform_create(self, serializer):
        instance = serializer.save()
        self.write_audit('新增', instance, serializer.validated_data)
        return instance

    def perform_update(self, serializer):
        instance = serializer.save()
        self.write_audit('修改', instance, serializer.validated_data)
        return instance

    def perform_destroy(self, instance):
        desc = str(instance)
        instance.delete()
        self.write_audit('删除', instance, {'desc': desc})

    def write_audit(self, action_label, instance, detail=None):
        from apps.common.utils import log_operation
        module = getattr(self, 'audit_module', self.__class__.__name__)
        log_operation(self.request, module, action_label, str(instance), detail or '')
