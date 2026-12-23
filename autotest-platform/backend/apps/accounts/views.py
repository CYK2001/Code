import base64
import csv
import io
import random
import re
import secrets
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import (AuthToken, LoginLog, OperationLog, Permission, Role,
                                  RolePermission, User, UserRole)
from apps.accounts.serializers import (RoleSerializer, UserCreateSerializer, UserSerializer,
                                       UserUpdateSerializer, build_menu_tree, build_perm_tree,
                                       validate_password_strength)
from apps.common.exceptions import BusinessError
from apps.common.pagination import StandardPagination
from apps.common.utils import BaseAPIView, BaseModelViewSetMixin, log_login, log_operation
from apps.projects.access import accessible_project_ids


# --------------------------------------------------------------------------
# 验证码
# --------------------------------------------------------------------------
CAPTCHA_CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def _captcha_svg(code):
    width, height = 112, 40
    colors = ['#2f6fb3', '#2e8b57', '#b35900', '#8a4fbe', '#c0392b']
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             '<rect width="100%" height="100%" fill="#f4f7fb"/>']
    for _ in range(5):
        x1, y1 = random.randint(0, width), random.randint(0, height)
        x2, y2 = random.randint(0, width), random.randint(0, height)
        parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{random.choice(colors)}" '
                     f'stroke-width="1" opacity="0.35"/>')
    for i, ch in enumerate(code):
        x = 12 + i * 24
        y = random.randint(26, 32)
        rot = random.randint(-14, 14)
        parts.append(f'<text x="{x}" y="{y}" font-size="24" font-weight="bold" font-family="Arial, sans-serif" '
                     f'fill="{random.choice(colors)}" transform="rotate({rot} {x + 8} {y - 8})">{ch}</text>')
    parts.append('</svg>')
    return ''.join(parts)


class CaptchaView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        code = ''.join(random.choices(CAPTCHA_CHARS, k=4))
        captcha_id = secrets.token_hex(12)
        cache.set(f'captcha:{captcha_id}', code, 300)
        svg = _captcha_svg(code)
        image = 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode('utf-8')).decode('ascii')
        return Response({'captcha_id': captcha_id, 'image': image, 'enabled': settings.CAPTCHA_ENABLED,
                         'expires_in': 300})


def _user_payload(user, token=None):
    data = UserSerializer(user).data
    perms = sorted(user.get_perm_codes())
    payload = {
        'user': data,
        'permissions': perms,
        'menus': build_menu_tree(user),
        'data_scope': user.get_data_scope(),
    }
    if token:
        payload['token'] = token
    return payload


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        username = str(request.data.get('username', '')).strip()
        password = str(request.data.get('password', ''))
        if not username or not password:
            raise BusinessError('请输入用户名和密码')

        if settings.CAPTCHA_ENABLED:
            captcha_id = str(request.data.get('captcha_id', ''))
            captcha_code = str(request.data.get('captcha_code', '')).strip().upper()
            cached = cache.get(f'captcha:{captcha_id}') if captcha_id else None
            cache.delete(f'captcha:{captcha_id}') if captcha_id else None
            if not cached or not captcha_code or cached != captcha_code:
                log_login(username, request, False, '验证码错误')
                raise BusinessError('验证码错误或已过期')

        user = User.objects.filter(username=username, is_deleted=False).first()
        if not user:
            log_login(username, request, False, '用户不存在')
            raise BusinessError('用户名或密码错误', status_code=400)

        now = timezone.now()
        if user.locked_until and user.locked_until > now:
            remain = int((user.locked_until - now).total_seconds() // 60) + 1
            log_login(username, request, False, '账号已锁定', user=user)
            raise BusinessError(f'账号已锁定，请 {remain} 分钟后重试', status_code=423)
        if user.status != User.STATUS_ACTIVE:
            log_login(username, request, False, '账号已禁用', user=user)
            raise BusinessError('账号已被禁用，请联系管理员', status_code=403)

        if not user.check_password(password):
            user.failed_login_count += 1
            if user.failed_login_count >= settings.LOGIN_FAIL_LIMIT:
                user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
                user.failed_login_count = 0
                user.save(update_fields=['failed_login_count', 'locked_until'])
                log_login(username, request, False, '密码错误，触发锁定', user=user)
                raise BusinessError(
                    f'用户名或密码错误，连续失败 {settings.LOGIN_FAIL_LIMIT} 次，账号锁定 {settings.LOGIN_LOCK_MINUTES} 分钟',
                    status_code=400)
            user.save(update_fields=['failed_login_count'])
            log_login(username, request, False, f'密码错误({user.failed_login_count})', user=user)
            raise BusinessError('用户名或密码错误', status_code=400)

        # 登录成功
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        user.save(update_fields=['failed_login_count', 'locked_until', 'last_login_at'])
        token_key = secrets.token_hex(24)
        AuthToken.objects.create(key=token_key, user=user, last_used_at=now)
        log_login(username, request, True, '登录成功', user=user)
        log_operation(request, '认证', '登录', username, f'IP {request.META.get("REMOTE_ADDR", "")}')
        return Response(_user_payload(user, token=token_key))


class LogoutView(BaseAPIView):
    perm_code = None

    def get_permissions(self):
        from rest_framework.permissions import IsAuthenticated
        return [IsAuthenticated()]

    def post(self, request):
        token = getattr(request, 'auth', None)
        if token:
            token.delete()
        log_operation(request, '认证', '退出登录', getattr(request.user, 'username', ''))
        return Response({'detail': '已退出登录'})


class MeView(BaseAPIView):
    perm_code = None

    def get_permissions(self):
        from rest_framework.permissions import IsAuthenticated
        return [IsAuthenticated()]

    def get(self, request):
        return Response(_user_payload(request.user))


class ProfileView(APIView):
    def put(self, request):
        user = request.user
        import re as _re
        updates = {}
        for field in ('name', 'email', 'department', 'phone'):
            if field in request.data:
                updates[field] = str(request.data.get(field) or '').strip()
        if 'name' in updates and not updates['name']:
            raise BusinessError('姓名不能为空')
        if 'email' in updates:
            if not updates['email']:
                raise BusinessError('邮箱不能为空')
            if not _re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', updates['email']):
                raise BusinessError('邮箱格式不正确')
        for field, val in updates.items():
            setattr(user, field, val[:128])
        user.save(update_fields=['name', 'email', 'department', 'phone', 'updated_at'])
        log_operation(request, '个人中心', '修改个人资料', user.username)
        return Response(UserSerializer(user).data)


class ChangePasswordView(APIView):
    def post(self, request):
        old_password = str(request.data.get('old_password', ''))
        new_password = str(request.data.get('new_password', ''))
        user = request.user
        if not user.check_password(old_password):
            raise BusinessError('原密码不正确')
        if old_password == new_password:
            raise BusinessError('新密码不能与原密码相同')
        validate_password_strength(new_password, user.username)
        user.set_password(new_password)
        user.pwd_updated_at = timezone.now()
        user.save(update_fields=['password', 'pwd_updated_at'])
        # 使其他会话失效，保留当前会话
        current = getattr(request, 'auth', None)
        qs = AuthToken.objects.filter(user=user)
        if current:
            qs = qs.exclude(pk=current.pk)
        qs.delete()
        log_operation(request, '个人中心', '修改密码', user.username)
        return Response({'detail': '密码修改成功'})


# --------------------------------------------------------------------------
# 用户管理
# --------------------------------------------------------------------------
def _active_admin_ids():
    return set(User.objects.filter(is_deleted=False, status=User.STATUS_ACTIVE)
               .filter(Q(is_superuser=True) | Q(user_roles__role__code='admin')).values_list('id', flat=True))


class UserViewSet(BaseModelViewSetMixin, viewsets.ModelViewSet):
    serializer_class = UserSerializer
    audit_module = '用户管理'
    perm_map = {
        'list': 'system:user:view', 'retrieve': 'system:user:view',
        'create': 'system:user:create', 'update': 'system:user:edit', 'partial_update': 'system:user:edit',
        'destroy': 'system:user:delete', 'reset_password': 'system:user:reset',
        'change_status': 'system:user:edit', 'import_users': 'system:user:import',
        'template': 'system:user:import',
    }

    def get_queryset(self):
        qs = User.objects.filter(is_deleted=False).order_by('-id')
        p = self.request.query_params
        keyword = p.get('keyword')
        if keyword:
            qs = qs.filter(Q(username__icontains=keyword) | Q(name__icontains=keyword) |
                           Q(email__icontains=keyword) | Q(department__icontains=keyword))
        status_val = p.get('status')
        if status_val:
            qs = qs.filter(status=status_val)
        role_code = p.get('role')
        if role_code:
            qs = qs.filter(user_roles__role__code=role_code)
        department = p.get('department')
        if department:
            qs = qs.filter(department__icontains=department)
        return qs.distinct()

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        data = UserSerializer(page, many=True).data
        return self.get_paginated_response(data)

    def retrieve(self, request, *args, **kwargs):
        return Response(UserSerializer(self.get_object()).data)

    def create(self, request, *args, **kwargs):
        s = UserCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = s.validated_data
        role_codes = data.get('role_codes') or ['tester']
        roles = list(Role.objects.filter(code__in=role_codes))
        if len(roles) != len(set(role_codes)):
            raise BusinessError('存在无效的角色编码')
        user = User.objects.create(
            username=data['username'], name=data.get('name', ''), email=data.get('email', ''),
            department=data.get('department', ''), phone=data.get('phone', ''),
            status=data.get('status') or 'active', pwd_updated_at=timezone.now(),
        )
        user.set_password(data['password'])
        user.save()
        UserRole.objects.bulk_create([UserRole(user=user, role=r) for r in roles])
        log_operation(request, self.audit_module, '新增用户', user.username,
                      f'角色: {",".join(role_codes)}')
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        user = self.get_object()
        partial = kwargs.pop('partial', False)
        s = UserUpdateSerializer(data=request.data, partial=partial)
        s.is_valid(raise_exception=True)
        data = s.validated_data
        changed = []
        for field in ('name', 'email', 'department', 'phone'):
            if field in data:
                setattr(user, field, data[field])
                changed.append(field)
        if changed:
            user.save(update_fields=changed + ['updated_at'])
        role_codes = data.get('role_codes')
        if role_codes is not None:
            if not role_codes:
                raise BusinessError('至少选择一个角色')
            roles = list(Role.objects.filter(code__in=role_codes))
            if len(roles) != len(set(role_codes)):
                raise BusinessError('存在无效的角色编码')
            if user.is_superuser and 'admin' not in role_codes:
                raise BusinessError('不能移除超级管理员的系统管理员角色')
            UserRole.objects.filter(user=user).delete()
            UserRole.objects.bulk_create([UserRole(user=user, role=r) for r in roles])
            changed.append('roles')
        log_operation(request, self.audit_module, '修改用户', user.username, f'字段: {",".join(changed)}')
        return Response(UserSerializer(user).data)

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if user.id == request.user.id:
            raise BusinessError('不能删除当前登录账号')
        if user.username == 'admin' and not user.is_deleted:
            raise BusinessError('系统管理员 admin 账户不允许删除')
        if user.id in _active_admin_ids() and len(_active_admin_ids()) <= 1:
            raise BusinessError('不允许删除最后一个处于启用状态的系统管理员')
        user.is_deleted = True
        user.status = User.STATUS_DISABLED
        user.username = f'{user.username}__deleted_{user.id}'
        user.save(update_fields=['is_deleted', 'status', 'username'])
        AuthToken.objects.filter(user=user).delete()
        UserRole.objects.filter(user=user).delete()
        log_operation(request, self.audit_module, '删除用户', f'{user.id}:{user.username}')
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='reset-password')
    def reset_password(self, request, pk=None):
        user = self.get_object()
        new_password = str(request.data.get('new_password') or '').strip()
        if not new_password:
            new_password = '88888888'  # 管理员重置统一使用默认密码
        validate_password_strength(new_password, user.username)
        user.set_password(new_password)
        user.pwd_updated_at = timezone.now()
        user.save(update_fields=['password', 'pwd_updated_at'])
        if user.id != request.user.id:
            AuthToken.objects.filter(user=user).delete()
        log_operation(request, self.audit_module, '重置密码', user.username)
        return Response({'detail': '密码已重置'})

    @action(detail=True, methods=['post'], url_path='status')
    def change_status(self, request, pk=None):
        user = self.get_object()
        target = str(request.data.get('status', ''))
        if target not in (User.STATUS_ACTIVE, User.STATUS_DISABLED):
            raise BusinessError('状态值不合法')
        if user.id == request.user.id and target == User.STATUS_DISABLED:
            raise BusinessError('不能禁用当前登录账号')
        if target == User.STATUS_DISABLED and user.id in _active_admin_ids() and len(_active_admin_ids()) <= 1:
            raise BusinessError('不允许禁用最后一个处于启用状态的系统管理员')
        user.status = target
        user.save(update_fields=['status'])
        if target == User.STATUS_DISABLED:
            AuthToken.objects.filter(user=user).delete()
        log_operation(request, self.audit_module, '启用账号' if target == 'active' else '禁用账号', user.username)
        return Response(UserSerializer(user).data)

    @action(detail=False, methods=['post'], url_path='import')
    def import_users(self, request):
        upload = request.FILES.get('file')
        mode = str(request.data.get('mode', 'skip'))
        if not upload:
            raise BusinessError('请上传导入文件（CSV 或 XLSX）')
        name_lower = upload.name.lower()
        if not (name_lower.endswith('.csv') or name_lower.endswith('.xlsx')):
            raise BusinessError('仅支持 .csv 或 .xlsx 文件')
        if upload.size > 10 * 1024 * 1024:
            raise BusinessError('文件不能超过 10 MB')

        rows = _parse_user_rows(upload, name_lower)
        if len(rows) > 500:
            raise BusinessError('单次导入不超过 500 条')

        failed = []
        valid = []
        seen = set()
        role_cache = {r.code: r for r in Role.objects.all()}
        role_name_map = {r.name: r for r in Role.objects.all()}
        for idx, row in enumerate(rows, start=2):
            try:
                username = str(row.get('username') or row.get('用户名') or '').strip()
                if not username:
                    raise BusinessError('用户名为空')
                if not re.match(r'^[A-Za-z0-9_.-]{3,32}$', username):
                    raise BusinessError('用户名格式不合法')
                if username in seen or User.objects.filter(username=username).exists():
                    raise BusinessError('用户名已存在')
                name = str(row.get('name') or row.get('姓名') or '').strip()
                if not name:
                    raise BusinessError('姓名不能为空')
                email = str(row.get('email') or row.get('邮箱') or '').strip()
                if not email:
                    raise BusinessError('邮箱不能为空')
                if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
                    raise BusinessError(f'邮箱格式不正确: {email}')
                password = str(row.get('password') or row.get('密码') or '').strip() or '88888888'
                validate_password_strength(password, username)
                role_text = str(row.get('role') or row.get('角色') or 'tester').strip()
                codes = [c.strip() for c in role_text.replace('，', ',').replace('|', ',').split(',') if c.strip()]
                if len(codes) > 1:
                    raise BusinessError('角色只能填写一个')
                roles = []
                for c in codes:
                    role = role_cache.get(c) or role_name_map.get(c)
                    if not role:
                        raise BusinessError(f'角色不存在: {c}')
                    roles.append(role)
                seen.add(username)
                valid.append({
                    'username': username, 'password': password, 'name': name, 'email': email,
                    'department': str(row.get('department') or row.get('部门') or '').strip(),
                    'phone': str(row.get('phone') or row.get('联系方式') or '').strip(),
                    'roles': roles,
                })
            except BusinessError as exc:
                failed.append({'row': idx, 'username': str(row.get('username') or row.get('用户名') or ''), 'reason': str(exc.detail)})

        created = 0
        if mode == 'rollback' and failed:
            created = 0
        else:
            for item in valid:
                user = User(username=item['username'], name=item['name'], email=item['email'],
                            department=item['department'], phone=item['phone'],
                            pwd_updated_at=timezone.now())
                user.set_password(item['password'])
                user.save()
                UserRole.objects.bulk_create([UserRole(user=user, role=r) for r in item['roles']])
                created += 1
        log_operation(request, self.audit_module, '批量导入用户', upload.name,
                      f'成功 {created} 条，失败 {len(failed)} 条，模式 {mode}')
        return Response({'total': len(rows), 'success_count': created, 'failed': failed,
                         'rolled_back': mode == 'rollback' and bool(failed)})

    @action(detail=False, methods=['get'], url_path='template')
    def template(self, request):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['username', 'name', 'email', 'department', 'phone', 'role', 'password'])
        writer.writerow(['zhangsan', '张三', 'zhangsan@example.com', '测试部', '13800000000', 'tester', '88888888'])
        content = '\ufeff' + buf.getvalue()
        resp = HttpResponse(content, content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = f"attachment; filename*=UTF-8''{quote('用户导入模板.csv')}"
        return resp


def _parse_user_rows(upload, name_lower):
    rows = []
    if name_lower.endswith('.csv'):
        raw = upload.read()
        text = None
        for enc in ('utf-8-sig', 'gbk', 'utf-8'):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise BusinessError('CSV 文件编码无法识别，请使用 UTF-8 或 GBK')
        reader = csv.DictReader(io.StringIO(text))
        for r in reader:
            cleaned = {str(k).strip(): (v.strip() if isinstance(v, str) else v) for k, v in r.items() if k}
            if any(str(v or '').strip() for v in cleaned.values()):
                rows.append(cleaned)
    else:
        try:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(upload.read()), read_only=True, data_only=True)
            ws = wb.active
            data = list(ws.iter_rows(values_only=True))
            if not data:
                raise BusinessError('文件内容为空')
            headers = [str(h).strip() if h is not None else '' for h in data[0]]
            for line in data[1:]:
                if line is None or all(c is None or str(c).strip() == '' for c in line):
                    continue
                rows.append({headers[i]: ('' if line[i] is None else line[i]) for i in range(min(len(headers), len(line)))})
        except BusinessError:
            raise
        except Exception:
            raise BusinessError('XLSX 文件解析失败，请检查文件格式')
    return rows


# --------------------------------------------------------------------------
# 角色与权限
# --------------------------------------------------------------------------
class RoleViewSet(BaseModelViewSetMixin, viewsets.ModelViewSet):
    serializer_class = RoleSerializer
    queryset = Role.objects.all().order_by('id')
    audit_module = '角色权限'
    pagination_class = None
    perm_map = {
        'list': 'system:role:view', 'retrieve': 'system:role:view',
        'create': 'system:role:edit', 'update': 'system:role:edit', 'partial_update': 'system:role:edit',
        'destroy': 'system:role:edit', 'grant': 'system:role:grant', 'copy': 'system:role:edit',
    }

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset()
        keyword = request.query_params.get('keyword')
        if keyword:
            qs = qs.filter(Q(name__icontains=keyword) | Q(code__icontains=keyword))
        return Response(RoleSerializer(qs, many=True).data)

    def create(self, request, *args, **kwargs):
        code = str(request.data.get('code', '')).strip()
        name = str(request.data.get('name', '')).strip()
        if not code or not name:
            raise BusinessError('角色编码与名称不能为空')
        if not re.match(r'^[A-Za-z0-9_:-]{2,32}$', code):
            raise BusinessError('角色编码须为 2-32 位字母、数字、下划线、冒号或短横线')
        if Role.objects.filter(code=code).exists():
            raise BusinessError('角色编码已存在')
        data_scope = str(request.data.get('data_scope', 'PROJECT'))
        if data_scope not in ('ALL', 'PROJECT'):
            raise BusinessError('数据范围不合法')
        role = Role.objects.create(code=code, name=name, description=str(request.data.get('description', '')),
                                   data_scope=data_scope, is_builtin=False)
        codes = request.data.get('permission_codes') or []
        self._set_permissions(role, codes)
        log_operation(request, self.audit_module, '新增角色', role.code, f'权限 {len(codes)} 项')
        return Response(RoleSerializer(role).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        role = self.get_object()
        if 'name' in request.data:
            role.name = str(request.data.get('name') or '').strip() or role.name
        if 'description' in request.data:
            role.description = str(request.data.get('description') or '')
        data_scope = request.data.get('data_scope')
        if data_scope:
            if data_scope not in ('ALL', 'PROJECT'):
                raise BusinessError('数据范围不合法')
            if role.code == 'admin' and data_scope != 'ALL':
                raise BusinessError('系统管理员角色的数据范围必须为全部数据')
            role.data_scope = data_scope
        role.save()
        if 'permission_codes' in request.data:
            if not request.user.has_perm_code('system:role:grant'):
                raise BusinessError('无权修改角色权限，请使用角色授权功能', status_code=403)
            self._set_permissions(role, request.data.get('permission_codes') or [])
        log_operation(request, self.audit_module, '修改角色', role.code)
        return Response(RoleSerializer(role).data)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        role = self.get_object()
        if role.is_builtin:
            raise BusinessError('内置角色不允许删除')
        if UserRole.objects.filter(role=role).exists():
            raise BusinessError('该角色下仍有用户，请先调整用户角色')
        code = role.code
        role.delete()
        log_operation(request, self.audit_module, '删除角色', code)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _set_permissions(self, role, codes):
        if not isinstance(codes, list):
            raise BusinessError('permission_codes 须为数组')
        perms = list(Permission.objects.filter(code__in=codes))
        found = {p.code for p in perms}
        unknown = [c for c in codes if c not in found]
        if unknown:
            raise BusinessError(f'存在无效的权限编码: {",".join(unknown[:5])}')
        RolePermission.objects.filter(role=role).delete()
        RolePermission.objects.bulk_create([RolePermission(role=role, permission=p) for p in perms])

    @action(detail=True, methods=['put'], url_path='permissions')
    def grant(self, request, pk=None):
        role = self.get_object()
        codes = request.data.get('codes')
        if codes is None:
            codes = request.data.get('permission_codes') or []
        self._set_permissions(role, codes)
        log_operation(request, self.audit_module, '角色授权', role.code, f'共 {len(codes)} 项权限')
        return Response(RoleSerializer(role).data)

    @action(detail=True, methods=['post'], url_path='copy')
    def copy(self, request, pk=None):
        source = self.get_object()
        code = str(request.data.get('code', '')).strip()
        name = str(request.data.get('name', '')).strip()
        if not code or not name:
            raise BusinessError('角色编码与名称不能为空')
        if Role.objects.filter(code=code).exists():
            raise BusinessError('角色编码已存在')
        role = Role.objects.create(code=code, name=name, description=f'复制自 {source.name}',
                                   data_scope=source.data_scope, is_builtin=False)
        RolePermission.objects.bulk_create([
            RolePermission(role=role, permission=rp.permission)
            for rp in source.role_permissions.select_related('permission')
        ])
        log_operation(request, self.audit_module, '复制角色', f'{source.code} -> {role.code}')
        return Response(RoleSerializer(role).data, status=status.HTTP_201_CREATED)


class PermissionTreeView(BaseAPIView):
    perm_code = 'system:role:view'

    def get(self, request):
        return Response(build_perm_tree())


# --------------------------------------------------------------------------
# 日志
# --------------------------------------------------------------------------
class LoginLogView(BaseAPIView):
    perm_code = 'system:log:view'

    def get(self, request):
        qs = LoginLog.objects.all().order_by('-id')
        keyword = request.query_params.get('keyword')
        if keyword:
            cond = Q(username__icontains=keyword) | Q(ip__icontains=keyword)
            # 支持按姓名搜索：命中姓名的用户名一并纳入
            name_hits = list(User.objects.filter(name__icontains=keyword)
                             .values_list('username', flat=True)[:200])
            if name_hits:
                cond |= Q(username__in=name_hits)
            qs = qs.filter(cond)
        success = request.query_params.get('success')
        if success in ('0', '1', 'true', 'false'):
            qs = qs.filter(success=success in ('1', 'true'))
        d_from, d_to = request.query_params.get('date_from'), request.query_params.get('date_to')
        if d_from:
            qs = qs.filter(created_at__date__gte=d_from)
        if d_to:
            qs = qs.filter(created_at__date__lte=d_to)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        # 附带姓名：前端除用户管理外统一展示姓名（回退用户名）
        unames = {x.username for x in page}
        name_map = dict(User.objects.filter(username__in=unames)
                        .values_list('username', 'name'))
        results = [{
            'id': x.id, 'username': x.username,
            'name': name_map.get(x.username, '') or x.username,
            'ip': x.ip, 'success': x.success,
            'message': x.message, 'created_at': x.created_at,
        } for x in page]
        return paginator.get_paginated_response(results)


class OperationLogView(BaseAPIView):
    perm_code = 'system:log:view'

    def get(self, request):
        qs = OperationLog.objects.all().order_by('-id')
        keyword = request.query_params.get('keyword')
        if keyword:
            cond = (Q(username__icontains=keyword) | Q(action__icontains=keyword) |
                    Q(target__icontains=keyword) | Q(module__icontains=keyword))
            # 支持按姓名搜索：命中姓名的用户名一并纳入
            name_hits = list(User.objects.filter(name__icontains=keyword)
                             .values_list('username', flat=True)[:200])
            if name_hits:
                cond |= Q(username__in=name_hits)
            qs = qs.filter(cond)
        module = request.query_params.get('module')
        if module:
            qs = qs.filter(module=module)
        d_from, d_to = request.query_params.get('date_from'), request.query_params.get('date_to')
        if d_from:
            qs = qs.filter(created_at__date__gte=d_from)
        if d_to:
            qs = qs.filter(created_at__date__lte=d_to)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        # 附带姓名：前端除用户管理外统一展示姓名（回退用户名）
        unames = {x.username for x in page}
        name_map = dict(User.objects.filter(username__in=unames)
                        .values_list('username', 'name'))
        results = [{
            'id': x.id, 'username': x.username,
            'name': name_map.get(x.username, '') or x.username,
            'module': x.module, 'action': x.action,
            'target': x.target, 'detail': x.detail, 'ip': x.ip, 'created_at': x.created_at,
        } for x in page]
        return paginator.get_paginated_response(results)


# --------------------------------------------------------------------------
# 工作台
# --------------------------------------------------------------------------
class DashboardView(APIView):
    def get(self, request):
        from apps.projects.models import PomPage, Project, TestCase
        from apps.reports.models import Report
        from apps.tasks.models import Task

        user = request.user
        pids = accessible_project_ids(user)
        project_qs = Project.objects.all() if pids is None else Project.objects.filter(id__in=pids)
        page_qs = PomPage.objects.all() if pids is None else PomPage.objects.filter(project_id__in=pids)
        case_qs = TestCase.objects.all() if pids is None else TestCase.objects.filter(project_id__in=pids)
        task_qs = Task.objects.all() if pids is None else Task.objects.filter(project_id__in=pids)
        report_qs = Report.objects.all() if pids is None else Report.objects.filter(project_id__in=pids)

        today = timezone.localtime().date()
        done_today = task_qs.filter(status=Task.STATUS_DONE, finished_at__date=today)
        done_all = task_qs.filter(status=Task.STATUS_DONE)
        recent = task_qs.select_related('project').order_by('-id')[:8]
        trend = list(done_all.order_by('-id')[:10].values('id', 'name', 'pass_rate', 'finished_at', 'created_at'))
        trend.reverse()

        counts = {
            'projects': project_qs.count(),
            'pages': page_qs.count(),
            'cases': case_qs.count(),
            'tasks': task_qs.count(),
            'reports': report_qs.count(),
            'tasks_running': task_qs.filter(status__in=[Task.STATUS_QUEUED, Task.STATUS_RUNNING, Task.STATUS_PENDING]).count(),
            'tasks_today_done': done_today.count(),
            'pass_rate_avg': round(
                sum(float(t.pass_rate or 0) for t in done_all.order_by('-id')[:10]) / max(done_all.order_by('-id')[:10].count(), 1), 2
            ) if done_all.exists() else 0,
        }
        if user.has_perm_code('system:user:view'):
            counts['users'] = User.objects.filter(is_deleted=False).count()

        return Response({
            'counts': counts,
            'recent_tasks': [{
                'id': t.id, 'name': t.name, 'project': t.project.name if t.project else '',
                'status': t.status, 'pass_rate': float(t.pass_rate or 0), 'total_cases': t.total_cases,
                'passed_cases': t.passed_cases, 'failed_cases': t.failed_cases,
                'created_at': t.created_at, 'finished_at': t.finished_at,
            } for t in recent],
            'trend': [{
                'id': t['id'], 'name': t['name'], 'pass_rate': float(t['pass_rate'] or 0),
                'finished_at': t['finished_at'] or t['created_at'],
            } for t in trend],
        })


class EmailSettingView(BaseAPIView):
    """系统级发件邮箱设置（管理员）。GET 查看 / PUT 保存 / POST 发送测试邮件。"""
    audit_module = '系统管理'

    def get_permissions(self):
        from rest_framework.permissions import IsAuthenticated
        from apps.common.permissions import HasPermCode
        code = 'system:email:edit' if self.request.method in ('PUT', 'POST') else 'system:email:view'
        return [IsAuthenticated(), HasPermCode(code)]

    def get(self, request):
        from apps.reports.services import get_email_config
        cfg = get_email_config()
        return Response({
            'host': cfg.get('host', ''), 'port': cfg.get('port', ''),
            'use_ssl': bool(cfg.get('use_ssl', True)), 'user': cfg.get('user', ''),
            'password_set': bool(cfg.get('password')),
            'from_name': cfg.get('from_name', ''),
            'from_email': cfg.get('from_email', ''),
            'fallback_env': bool(settings.EMAIL_HOST),
        })

    def put(self, request):
        from apps.reports.services import save_email_config, get_email_config
        data = request.data or {}
        port = data.get('port')
        if port not in (None, '', '0') and not str(port).isdigit():
            raise BusinessError('端口须为数字')
        save_email_config(data)
        log_operation(request, self.audit_module, '更新邮件设置', data.get('host') or '-')
        cfg = get_email_config()
        return Response({'message': '保存成功', 'configured': bool(cfg.get('host')),
                         'password_set': bool(cfg.get('password'))})

    def post(self, request):
        """发送测试邮件验证配置。"""
        from apps.reports.services import get_email_config, send_email_message
        to = str(request.data.get('to') or '').strip()
        if not to:
            raise BusinessError('请填写测试收件邮箱')
        cfg = get_email_config()
        if not cfg.get('host') and not settings.EMAIL_HOST:
            raise BusinessError('请先保存 SMTP 服务器配置')
        ok, detail = send_email_message(
            '自动化测试平台 - 邮箱配置验证',
            f'您的发件邮箱配置已生效，任务完成/异常通知将发送到此地址。\n\n时间：{timezone.localtime():%Y-%m-%d %H:%M:%S}\n'
            f'发件账号：{cfg.get("user") or settings.EMAIL_HOST_USER}\n'
            f'SMTP 服务器：{cfg.get("host") or settings.EMAIL_HOST}',
            [to],
            html_body=(f'<div style="font-family:\'Microsoft YaHei\',Arial,sans-serif;font-size:14px;color:#222">'
                       f'<p>您的发件邮箱配置<b>已生效</b>，任务完成 / 异常通知将发送到此地址。</p>'
                       f'<p style="color:#666;font-size:13px">SMTP：{cfg.get("host") or settings.EMAIL_HOST}　'
                       f'账号：{cfg.get("user") or settings.EMAIL_HOST_USER}</p>'
                       f'<p style="color:#999;font-size:12px">本邮件由自动化测试平台自动发送，请勿直接回复。</p></div>'))
        log_operation(request, self.audit_module, '发送测试邮件', to, detail)
        if not ok:
            raise BusinessError(f'测试邮件发送失败：{detail}')
        return Response({'message': f'测试邮件已发送至 {to}，请查收'})
