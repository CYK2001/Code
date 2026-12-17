import re

from django.conf import settings
from rest_framework import serializers

from apps.accounts.models import Permission, Role, User, UserRole
from apps.common.exceptions import BusinessError


def validate_password_strength(password, username=None):
    if not password:
        raise BusinessError('密码不能为空')
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        raise BusinessError(f'密码长度不能少于 {settings.PASSWORD_MIN_LENGTH} 位')
    if username and password.lower() == username.lower():
        raise BusinessError('密码不能与用户名相同')
    return password


class RoleBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ['id', 'code', 'name', 'data_scope', 'is_builtin']


class UserSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    role_codes = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'name', 'email', 'department', 'phone', 'status',
                  'is_superuser', 'roles', 'role_codes', 'last_login_at', 'date_joined',
                  'pwd_updated_at', 'is_deleted']
        read_only_fields = ['id', 'username', 'is_superuser', 'last_login_at', 'date_joined', 'is_deleted']

    def get_roles(self, obj):
        return [{'id': r.id, 'code': r.code, 'name': r.name} for r in obj.get_roles()]

    def get_role_codes(self, obj):
        return [r.code for r in obj.get_roles()]


class UserCreateSerializer(serializers.Serializer):
    DEFAULT_PASSWORD = '88888888'
    username = serializers.CharField(max_length=64)
    password = serializers.CharField(max_length=64, required=False, allow_blank=True, default=DEFAULT_PASSWORD)
    name = serializers.CharField(max_length=64)
    email = serializers.CharField(max_length=128)
    department = serializers.CharField(max_length=64, required=False, allow_blank=True, default='')
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default='')
    role_codes = serializers.ListField(child=serializers.CharField(), required=False)
    status = serializers.CharField(required=False, default='active')

    def validate_username(self, value):
        value = value.strip()
        if not re.match(r'^[A-Za-z0-9_.-]{3,32}$', value):
            raise serializers.ValidationError('用户名须为 3-32 位字母、数字、下划线、点或短横线')
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError('用户名已存在')
        return value

    def validate_name(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('姓名不能为空')
        return value

    def validate_email(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('邮箱不能为空')
        if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', value):
            raise serializers.ValidationError('邮箱格式不正确')
        return value

    def validate_password(self, value):
        value = (value or '').strip() or self.DEFAULT_PASSWORD
        return validate_password_strength(value, self.initial_data.get('username'))


class UserUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=64, required=False)
    email = serializers.CharField(max_length=128, required=False, allow_blank=True)
    department = serializers.CharField(max_length=64, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    role_codes = serializers.ListField(child=serializers.CharField(), required=False)

    def validate_name(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('姓名不能为空')
        return value

    def validate_email(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('邮箱不能为空')
        if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', value):
            raise serializers.ValidationError('邮箱格式不正确')
        return value


class RoleSerializer(serializers.ModelSerializer):
    permission_codes = serializers.SerializerMethodField()
    user_count = serializers.SerializerMethodField()
    permission_count = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ['id', 'code', 'name', 'description', 'data_scope', 'is_builtin',
                  'permission_codes', 'permission_count', 'user_count', 'created_at']

    def get_permission_codes(self, obj):
        return list(obj.role_permissions.values_list('permission__code', flat=True))

    def get_user_count(self, obj):
        return UserRole.objects.filter(role=obj).count()

    def get_permission_count(self, obj):
        return obj.role_permissions.count()


class PermTreeSerializer(serializers.ModelSerializer):
    children = serializers.SerializerMethodField()

    class Meta:
        model = Permission
        fields = ['id', 'code', 'name', 'type', 'route', 'icon', 'sort', 'description', 'children']

    def get_children(self, obj):
        return [dict(item) for item in []]


def build_perm_tree():
    perms = list(Permission.objects.all().order_by('sort', 'id'))
    node_map = {
        p.id: {'id': p.id, 'code': p.code, 'name': p.name, 'type': p.type, 'route': p.route,
               'icon': p.icon, 'sort': p.sort, 'description': p.description, 'children': []}
        for p in perms
    }
    roots = []
    for p in perms:
        node = node_map[p.id]
        if p.parent_id and p.parent_id in node_map:
            node_map[p.parent_id]['children'].append(node)
        else:
            roots.append(node)
    return roots


def build_menu_tree(user):
    """按用户权限生成前端菜单树（仅 menu 类型）。"""
    codes = user.get_perm_codes()
    perms = list(Permission.objects.filter(type='menu', code__in=codes).order_by('sort', 'id'))
    node_map = {
        p.id: {'code': p.code, 'name': p.name, 'route': p.route, 'icon': p.icon, 'children': []}
        for p in perms
    }
    roots = []
    for p in perms:
        node = node_map[p.id]
        if p.parent_id and p.parent_id in node_map:
            node_map[p.parent_id]['children'].append(node)
        else:
            roots.append(node)

    # 分组菜单无子菜单时不展示
    def clean(nodes):
        out = []
        for n in nodes:
            n['children'] = clean(n['children'])
            if n['route'] or n['children']:
                out.append(n)
        return out

    return clean(roots)
