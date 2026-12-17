from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed


class TokenAuthentication(BaseAuthentication):
    """请求头 Authorization: Token <key>。

    自定义令牌表：记录签发时间与最近使用时间，空闲超过 SESSION_IDLE_MINUTES 自动失效。
    """

    keyword = b'token'

    def authenticate(self, request):
        from apps.accounts.models import AuthToken

        header = get_authorization_header(request).split()
        if not header or header[0].lower() != self.keyword:
            return None
        if len(header) != 2:
            raise AuthenticationFailed('登录凭证格式错误')
        key = header[1].decode('utf-8', errors='ignore')
        token = AuthToken.objects.select_related('user').filter(key=key).first()
        if not token:
            raise AuthenticationFailed('登录凭证无效，请重新登录')

        now = timezone.now()
        idle_seconds = (now - token.last_used_at).total_seconds()
        if idle_seconds > settings.SESSION_IDLE_MINUTES * 60:
            token.delete()
            raise AuthenticationFailed('登录已超时，请重新登录')

        user = token.user
        if not user.is_active_account:
            token.delete()
            raise AuthenticationFailed('账号已被禁用或删除')

        token.last_used_at = now
        token.save(update_fields=['last_used_at'])
        return (user, token)

    def authenticate_header(self, request):
        return 'Token'
