"""初始化权限点、内置角色与管理员账号（幂等）。"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import Permission, Role, RolePermission, User, UserRole
from apps.common.permission_defs import PERMISSIONS, ROLE_DEFS


class Command(BaseCommand):
    help = '初始化权限点、内置角色（admin/pm/tester/guest）与默认管理员账号'

    def handle(self, *args, **options):
        with transaction.atomic():
            # 1) 权限点
            perm_map = {}
            for code, name, ptype, parent_code, route, icon, sort in PERMISSIONS:
                perm, _ = Permission.objects.update_or_create(
                    code=code,
                    defaults=dict(name=name, type=ptype, route=route, icon=icon, sort=sort),
                )
                perm_map[code] = (perm, parent_code)
            for code, (perm, parent_code) in perm_map.items():
                parent = perm_map[parent_code][0] if parent_code and parent_code in perm_map else None
                if perm.parent_id != (parent.id if parent else None):
                    perm.parent = parent
                    perm.save(update_fields=['parent'])

            # 2) 内置角色
            for role_code, cfg in ROLE_DEFS.items():
                role, _ = Role.objects.update_or_create(
                    code=role_code,
                    defaults=dict(name=cfg['name'], description=cfg['description'],
                                  data_scope=cfg['data_scope'], is_builtin=True),
                )
                RolePermission.objects.filter(role=role).delete()
                target_perms = [perm_map[c][0] for c in cfg['codes'] if c in perm_map]
                RolePermission.objects.bulk_create(
                    [RolePermission(role=role, permission=p) for p in target_perms]
                )

            # 3) 默认管理员
            admin, created = User.objects.get_or_create(
                username='admin',
                defaults=dict(name='系统管理员', email='admin@example.com', is_superuser=True),
            )
            if created:
                admin.set_password('88888888')
                admin.save()
            admin_role = Role.objects.get(code='admin')
            UserRole.objects.get_or_create(user=admin, role=admin_role)

        self.stdout.write(self.style.SUCCESS(
            f'初始化完成：权限点 {len(PERMISSIONS)} 个，角色 {len(ROLE_DEFS)} 个；'
            f'管理员 admin / 88888888（{"新建" if created else "已存在"}）'
        ))
