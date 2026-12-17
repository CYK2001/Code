from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    def create_user(self, username, password=None, **extra):
        if not username:
            raise ValueError('用户名不能为空')
        user = self.model(username=username, **extra)
        user.set_password(password or '')
        user.save(using=self._db)
        return user

    def create_superuser(self, username, password=None, **extra):
        extra.setdefault('is_superuser', True)
        extra.setdefault('name', '系统管理员')
        return self.create_user(username, password, **extra)


class User(AbstractBaseUser):
    STATUS_ACTIVE = 'active'
    STATUS_DISABLED = 'disabled'
    STATUS_CHOICES = ((STATUS_ACTIVE, '启用'), (STATUS_DISABLED, '禁用'))

    username = models.CharField('用户名', max_length=64, unique=True)
    name = models.CharField('姓名', max_length=64, blank=True, default='')
    email = models.CharField('邮箱', max_length=128, blank=True, default='')
    department = models.CharField('部门', max_length=64, blank=True, default='')
    phone = models.CharField('联系方式', max_length=32, blank=True, default='')
    status = models.CharField('状态', max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    is_superuser = models.BooleanField('超级管理员', default=False)
    is_deleted = models.BooleanField('已删除', default=False)
    failed_login_count = models.IntegerField('连续登录失败次数', default=0)
    locked_until = models.DateTimeField('锁定截止时间', null=True, blank=True)
    last_login_at = models.DateTimeField('最后登录时间', null=True, blank=True)
    pwd_updated_at = models.DateTimeField('密码修改时间', null=True, blank=True)
    date_joined = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = []

    class Meta:
        db_table = 'sys_user'
        verbose_name = '用户'

    def __str__(self):
        return f'{self.username}({self.name})' if self.name else self.username

    # ---- Django 认证框架需要的方法 ----
    @property
    def is_active(self):
        return self.is_active_account

    @property
    def is_staff(self):
        return self.is_superuser

    @property
    def is_active_account(self):
        return self.status == self.STATUS_ACTIVE and not self.is_deleted

    def has_perm(self, perm, obj=None):
        return self.has_perm_code(perm)

    def has_module_perms(self, app_label):
        return self.is_superuser

    def get_short_name(self):
        return self.name or self.username

    # ---- 业务方法 ----
    def get_perm_codes(self):
        if hasattr(self, '_perm_code_cache'):
            return self._perm_code_cache
        if self.is_superuser:
            codes = set(Permission.objects.values_list('code', flat=True))
        else:
            role_ids = UserRole.objects.filter(user_id=self.id).values_list('role_id', flat=True)
            codes = set(
                RolePermission.objects.filter(role_id__in=list(role_ids))
                .values_list('permission__code', flat=True)
            )
        self._perm_code_cache = codes
        return codes

    def has_perm_code(self, code):
        if not code:
            return False
        if self.is_superuser:
            return True
        return code in self.get_perm_codes()

    def get_roles(self):
        return list(Role.objects.filter(user_roles__user_id=self.id).distinct())

    def get_data_scope(self):
        """数据范围：ALL 查看全部项目；PROJECT 仅参与项目。"""
        if self.is_superuser:
            return 'ALL'
        roles = self.get_roles()
        if any(r.data_scope == 'ALL' for r in roles):
            return 'ALL'
        return 'PROJECT'


class Role(models.Model):
    SCOPE_ALL = 'ALL'
    SCOPE_PROJECT = 'PROJECT'
    SCOPE_CHOICES = ((SCOPE_ALL, '全部数据'), (SCOPE_PROJECT, '仅参与项目'))

    code = models.CharField('角色编码', max_length=64, unique=True)
    name = models.CharField('角色名称', max_length=64)
    description = models.CharField('说明', max_length=255, blank=True, default='')
    data_scope = models.CharField('数据范围', max_length=16, choices=SCOPE_CHOICES, default=SCOPE_PROJECT)
    is_builtin = models.BooleanField('内置角色', default=False)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        db_table = 'sys_role'
        verbose_name = '角色'

    def __str__(self):
        return self.name


class Permission(models.Model):
    TYPE_MENU = 'menu'
    TYPE_ACTION = 'action'
    TYPE_CHOICES = ((TYPE_MENU, '菜单'), (TYPE_ACTION, '操作/接口'))

    code = models.CharField('权限编码', max_length=80, unique=True)
    name = models.CharField('权限名称', max_length=64)
    type = models.CharField('类型', max_length=16, choices=TYPE_CHOICES, default=TYPE_ACTION)
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='children')
    route = models.CharField('前端路由', max_length=128, blank=True, default='')
    icon = models.CharField('菜单图标', max_length=64, blank=True, default='')
    sort = models.IntegerField('排序', default=0)
    description = models.CharField('说明', max_length=255, blank=True, default='')

    class Meta:
        db_table = 'sys_permission'
        ordering = ['sort', 'id']
        verbose_name = '权限点'

    def __str__(self):
        return self.name


class UserRole(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_roles')
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='user_roles')

    class Meta:
        db_table = 'sys_user_role'
        unique_together = ('user', 'role')


class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='role_permissions')
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE, related_name='role_permissions')

    class Meta:
        db_table = 'sys_role_permission'
        unique_together = ('role', 'permission')


class AuthToken(models.Model):
    key = models.CharField('令牌', max_length=64, primary_key=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tokens')
    created_at = models.DateTimeField('签发时间', auto_now_add=True)
    last_used_at = models.DateTimeField('最近使用时间', default=timezone.now)

    class Meta:
        db_table = 'sys_auth_token'


class LoginLog(models.Model):
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=64)
    ip = models.CharField(max_length=64, blank=True, default='')
    success = models.BooleanField(default=False)
    message = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'sys_login_log'
        ordering = ['-id']


class OperationLog(models.Model):
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=64, blank=True, default='')
    module = models.CharField(max_length=64, blank=True, default='')
    action = models.CharField(max_length=64, blank=True, default='')
    target = models.CharField(max_length=200, blank=True, default='')
    detail = models.TextField(blank=True, default='')
    ip = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'sys_operation_log'
        ordering = ['-id']


class SystemConfig(models.Model):
    """系统级键值配置（邮件 SMTP 等）；敏感值（密码）加密存储。"""
    key = models.CharField('配置键', max_length=64, unique=True)
    value = models.TextField('配置值', blank=True, default='')
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        db_table = 'sys_config'

    @classmethod
    def get(cls, key, default=''):
        row = cls.objects.filter(key=key).first()
        return row.value if row else default

    @classmethod
    def set(cls, key, value):
        cls.objects.update_or_create(key=key, defaults=dict(value=value or ''))
