from rest_framework.permissions import BasePermission


class HasPermCode(BasePermission):
    """按权限点编码鉴权；编码为空或未配置时默认拒绝。"""

    message = '无权限执行该操作'

    def __init__(self, code=None):
        self.code = code

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        if not self.code:
            return False
        return user.has_perm_code(self.code)
