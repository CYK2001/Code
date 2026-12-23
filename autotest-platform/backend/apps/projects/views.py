import io
import json
import re

from django.db import transaction
from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.models import User
from apps.common.exceptions import BusinessError
from apps.common.utils import (BaseModelViewSetMixin, build_download_response, encrypt_text,
                               log_operation)
from apps.projects.access import ensure_project_access, get_manager, require_project_role, scope_queryset
from apps.projects.models import (Environment, PomAction, PomActionStep, PomElement, PomPage,
                                  Project, ProjectMember, SuiteCase, TestCase,
                                  TestPlan, TestStep, TestSuite)
from apps.projects.serializers import (EnvironmentSerializer, PomActionSerializer,
                                       PomElementSerializer,
                                       PomPageSerializer, PomPageVersionDetailSerializer,
                                       PomPageVersionSerializer, ProjectMemberSerializer,
                                       ProjectSerializer, TestCaseDetailSerializer,
                                       TestCaseListSerializer, TestPlanSerializer,
                                       TestSuiteSerializer, validate_action_step_payload,
                                       validate_step_payload)
from apps.projects.services import (compare_snapshots, export_page_code,
                                    take_page_snapshot)
from apps.reports.services import export_project_bundle


def ensure_writable(project):
    if project.status == Project.STATUS_ARCHIVED:
        raise BusinessError('项目已归档，只读不可修改')


def _get_project(project_id):
    project = Project.objects.filter(id=project_id).first()
    if not project:
        raise BusinessError('项目不存在', status_code=404)
    return project


class ProjectRoleGuardMixin:
    """项目角色第二层校验（在全局权限点校验之后执行）。
    - role_required：显式声明 action → 最低项目角色（manager/tester/guest）
    - 未显式声明的写请求（非 GET 且属于增删改或自定义写 action）默认需要 tester 及以上
    - GET 请求一律放行（guest 只读可见）
    - 系统角色（超管 / ALL 数据范围）不参与项目角色判断：项目内操作一律看成员表的项目角色，
      非项目成员即使系统管理员也不能写（可按数据范围只读查看）。
    项目内操作权限以项目角色为权威；全局权限点只控制菜单、数据范围与平台级操作。"""
    role_required = {}

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self._guard_project_role()

    def _guard_project_role(self):
        if self.request.method == 'GET':
            return
        action = getattr(self, 'action', None)
        need = self.role_required.get(action, 'tester')
        user = self.request.user
        pid = self._guard_project_id()
        if not pid:
            return
        project = Project.objects.filter(id=pid).first()
        if project:
            require_project_role(user, project, need)

    def _guard_project_id(self):
        data = getattr(self.request, 'data', None)
        if isinstance(data, dict):
            pid = data.get('project') or data.get('project_id')
            if pid:
                return pid
        if self.kwargs.get('pk'):
            obj = self.get_object()
            return getattr(obj, 'project_id', None) or obj.id
        return None


# ==========================================================================
# 项目 / 成员 / 环境
# ==========================================================================
class ProjectViewSet(ProjectRoleGuardMixin, BaseModelViewSetMixin, viewsets.ModelViewSet):
    serializer_class = ProjectSerializer
    audit_module = '项目管理'
    # 项目设置与成员维护需要项目管理员角色；环境维护 tester 即可
    role_required = {
        'update': 'manager', 'partial_update': 'manager', 'archive': 'manager',
        'destroy': 'manager', 'members': 'manager', 'member_detail': 'manager',
        'environment_detail': 'tester',
    }
    perm_map = {
        'list': 'project:view', 'retrieve': 'project:view', 'create': 'project:create',
        'update': 'project:view', 'partial_update': 'project:view', 'destroy': 'project:delete',
        'archive': 'project:view', 'members': 'project:view', 'member_detail': 'project:view',
        'member_suggest': 'project:view',
        'environments': 'project:view', 'environment_detail': 'project:view', 'stats': 'project:view',
        'export_bundle': 'report:export',
    }

    def get_queryset(self):
        qs = scope_queryset(self.request.user, Project.objects.select_related('owner'), field='id')
        p = self.request.query_params
        keyword = p.get('keyword')
        if keyword:
            qs = qs.filter(Q(name__icontains=keyword) | Q(code__icontains=keyword))
        if p.get('status'):
            qs = qs.filter(status=p.get('status'))
        return qs.order_by('-id')

    def create(self, request):
        code = str(request.data.get('code', '')).strip()
        name = str(request.data.get('name', '')).strip()
        if not re.match(r'^[A-Za-z0-9_-]{2,32}$', code):
            raise BusinessError('项目编码须为 2-32 位字母、数字、下划线或短横线')
        if not name:
            raise BusinessError('项目名称不能为空')
        if Project.objects.filter(code=code).exists():
            raise BusinessError('项目编码已存在')
        project = Project.objects.create(
            code=code, name=name, description=str(request.data.get('description', '') or ''),
            owner=request.user,
        )
        ProjectMember.objects.create(project=project, user=request.user, project_role='manager')
        log_operation(request, self.audit_module, '创建项目', f'{project.code} {project.name}')
        return Response(ProjectSerializer(project, context={'request': request}).data,
                        status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        project = self.get_object()
        kwargs.pop('partial', None)
        data = request.data
        if 'name' in data:
            name = str(data.get('name') or '').strip()
            if not name:
                raise BusinessError('项目名称不能为空')
            project.name = name
        if 'description' in data:
            project.description = str(data.get('description') or '')
        if 'code' in data and str(data.get('code')).strip() != project.code:
            code = str(data.get('code')).strip()
            if not re.match(r'^[A-Za-z0-9_-]{2,32}$', code):
                raise BusinessError('项目编码格式不合法')
            if Project.objects.filter(code=code).exclude(id=project.id).exists():
                raise BusinessError('项目编码已存在')
            project.code = code
        if 'notify_emails' in data:
            emails = [x.strip() for x in str(data.get('notify_emails') or '').replace('；', ';').replace(';', ',').split(',') if x.strip()]
            email_re = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
            for x in emails:
                if not email_re.match(x):
                    raise BusinessError(f'邮箱格式不正确：{x}')
            project.notify_emails = ','.join(emails)
        project.save()
        log_operation(request, self.audit_module, '修改项目', f'{project.code} {project.name}')
        return Response(ProjectSerializer(project, context={'request': request}).data)

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        project = self.get_object()
        if project.tasks.filter(status__in=['queued', 'running', 'pending']).exists():
            raise BusinessError('项目存在未完成的任务，不能删除')
        desc = f'{project.code} {project.name}'
        project.delete()
        log_operation(request, self.audit_module, '删除项目', desc)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='archive')
    def archive(self, request, pk=None):
        project = self.get_object()
        target = str(request.data.get('status') or ('archived' if project.status == 'active' else 'active'))
        if target not in ('active', 'archived'):
            raise BusinessError('状态值不合法')
        project.status = target
        project.save(update_fields=['status', 'updated_at'])
        log_operation(request, self.audit_module, '归档项目' if target == 'archived' else '恢复项目',
                      f'{project.code} {project.name}')
        return Response(ProjectSerializer(project, context={'request': request}).data)

    # ------------------------------ 成员 ------------------------------
    @action(detail=True, methods=['get', 'post'], url_path='members')
    def members(self, request, pk=None):
        project = self.get_object()
        if request.method == 'GET':
            qs = project.members.select_related('user').order_by('id')
            return Response(ProjectMemberSerializer(qs, many=True).data)
        require_project_role(request.user, project, 'manager')
        ensure_writable(project)
        username = str(request.data.get('username', '')).strip()
        role = str(request.data.get('project_role', 'tester'))
        if role not in ('manager', 'tester', 'guest'):
            raise BusinessError('项目角色不合法')
        user = User.objects.filter(username=username, is_deleted=False).first()
        if not user:
            raise BusinessError('用户不存在')
        if user.status != User.STATUS_ACTIVE:
            raise BusinessError('该用户已被禁用，无法加入项目')
        transferred = None
        if role == 'manager':
            # 项目管理员唯一：设置为 manager 即转交，原管理员降为只读访客
            current = get_manager(project)
            if current and current.user_id != user.id:
                current.project_role = 'guest'
                current.save(update_fields=['project_role'])
                transferred = current.user.username
        member, created = ProjectMember.objects.update_or_create(
            project=project, user=user, defaults={'project_role': role})
        desc = f'{project.code}:{username}({role})'
        if transferred:
            desc += f' [管理员由 {transferred} 转交，原管理员降为只读]'
        log_operation(request, self.audit_module, '添加项目成员', desc)
        return Response(ProjectMemberSerializer(member).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='member-suggest')
    def member_suggest(self, request, pk=None):
        """添加成员时的用户联想：按用户名/姓名模糊搜索；已加入成员带 joined 标记（前端置灰不可选）。
        注意：搜索参数用 q 而非 keyword，避免与 get_queryset 的项目 keyword 过滤冲突。"""
        project = self.get_object()
        require_project_role(request.user, project, 'manager')
        keyword = str(request.query_params.get('q', '')).strip()
        if not keyword:
            return Response([])
        exist_ids = set(project.members.values_list('user_id', flat=True)) | {project.owner_id}
        qs = (User.objects.filter(is_deleted=False, status=User.STATUS_ACTIVE)
              .filter(Q(username__icontains=keyword) | Q(name__icontains=keyword))
              .order_by('username')[:10])
        return Response([{'username': u.username, 'name': u.name, 'department': u.department,
                          'email': u.email, 'joined': u.id in exist_ids} for u in qs])

    @action(detail=True, methods=['put', 'delete'], url_path=r'members/(?P<member_id>[^/.]+)')
    def member_detail(self, request, pk=None, member_id=None):
        project = self.get_object()
        require_project_role(request.user, project, 'manager')
        ensure_writable(project)
        member = ProjectMember.objects.filter(id=member_id, project=project).select_related('user').first()
        if not member:
            raise BusinessError('成员不存在', status_code=404)
        if request.method == 'PUT':
            role = str(request.data.get('project_role', ''))
            if role not in ('manager', 'tester', 'guest'):
                raise BusinessError('项目角色不合法')
            transferred = None
            if role == 'manager':
                # 转交：项目只保留一名管理员，原管理员降为只读访客
                current = get_manager(project)
                if current and current.id != member.id:
                    current.project_role = 'guest'
                    current.save(update_fields=['project_role'])
                    transferred = current.user.username
            elif member.project_role == 'manager':
                raise BusinessError('项目管理员不能直接降级，只能转交给其他成员')
            member.project_role = role
            member.save(update_fields=['project_role'])
            desc = f'{project.code}:{member.user.username}({role})'
            if transferred:
                desc += f' [管理员由 {transferred} 转交，原管理员降为只读]'
            log_operation(request, self.audit_module, '调整成员角色', desc)
            return Response(ProjectMemberSerializer(member).data)
        if member.project_role == 'manager':
            raise BusinessError('项目管理员不能移除，请先转交给其他成员')
        username = member.user.username
        member.delete()
        log_operation(request, self.audit_module, '移除项目成员', f'{project.code}:{username}')
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ------------------------------ 环境 ------------------------------
    def _apply_env_payload(self, env, data):
        for field in ('name', 'base_url', 'browser', 'headless', 'timeout', 'username', 'description', 'is_default'):
            if field in data:
                val = data.get(field)
                if field in ('headless', 'is_default'):
                    val = str(val).lower() in ('1', 'true', 'yes', 'on')
                elif field == 'timeout':
                    try:
                        val = int(val)
                    except (TypeError, ValueError):
                        raise BusinessError('超时时间须为 1-120 之间的整数')
                    if not (1 <= val <= 120):
                        raise BusinessError('超时时间须在 1-120 秒之间')
                elif field == 'base_url':
                    val = str(val).strip().rstrip('/')
                setattr(env, field, val)
        if 'password' in data:
            pwd = str(data.get('password') or '')
            env.password_enc = encrypt_text(pwd) if pwd else ''
        if str(data.get('clear_password', '')).lower() in ('1', 'true', 'yes'):
            env.password_enc = ''
        if env.is_default:
            Environment.objects.filter(project=env.project).exclude(id=env.id or 0).update(is_default=False)

    @action(detail=True, methods=['get', 'post'], url_path='environments')
    def environments(self, request, pk=None):
        project = self.get_object()
        if request.method == 'GET':
            qs = project.environments.all()
            return Response(EnvironmentSerializer(qs, many=True).data)
        require_project_role(request.user, project, 'tester')
        ensure_writable(project)
        name = str(request.data.get('name', '')).strip()
        base_url = str(request.data.get('base_url', '')).strip().rstrip('/')
        if not name or not base_url:
            raise BusinessError('环境名称与被测系统地址不能为空')
        if not re.match(r'^https?://[^\s]+$', base_url):
            raise BusinessError('被测系统地址须以 http:// 或 https:// 开头')
        timeout = int(request.data.get('timeout') or 10)
        if timeout < 1 or timeout > 120:
            raise BusinessError('超时时间须在 1-120 秒之间')
        browser = str(request.data.get('browser') or 'edge')
        if browser not in ('chrome', 'edge', 'firefox'):
            raise BusinessError('浏览器类型不合法')
        if project.environments.filter(name=name).exists():
            raise BusinessError('环境名称已存在')
        env = Environment(project=project, name=name, base_url=base_url, browser=browser,
                          timeout=timeout, headless=True, is_default=False)
        self._apply_env_payload(env, request.data)
        if not project.environments.exists():
            env.is_default = True
        env.save()
        log_operation(request, self.audit_module, '新增测试环境', f'{project.code}:{env.name}')
        return Response(EnvironmentSerializer(env).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['put', 'delete'], url_path=r'environments/(?P<env_id>[^/.]+)')
    def environment_detail(self, request, pk=None, env_id=None):
        project = self.get_object()
        ensure_writable(project)
        env = Environment.objects.filter(id=env_id, project=project).first()
        if not env:
            raise BusinessError('测试环境不存在', status_code=404)
        if request.method == 'PUT':
            data = request.data
            if 'name' in data:
                name = str(data.get('name') or '').strip()
                if not name:
                    raise BusinessError('环境名称不能为空')
                if project.environments.filter(name=name).exclude(id=env.id).exists():
                    raise BusinessError('环境名称已存在')
            if 'base_url' in data:
                base_url = str(data.get('base_url') or '').strip().rstrip('/')
                if not re.match(r'^https?://[^\s]+$', base_url):
                    raise BusinessError('被测系统地址须以 http:// 或 https:// 开头')
            if 'browser' in data and data.get('browser') not in ('chrome', 'edge', 'firefox'):
                raise BusinessError('浏览器类型不合法')
            if 'timeout' in data:
                try:
                    t = int(data.get('timeout') or 0)
                except (TypeError, ValueError):
                    raise BusinessError('超时时间须为 1-120 之间的整数')
                if not (1 <= t <= 120):
                    raise BusinessError('超时时间须在 1-120 秒之间')
            self._apply_env_payload(env, data)
            env.save()
            log_operation(request, self.audit_module, '修改测试环境', f'{project.code}:{env.name}')
            return Response(EnvironmentSerializer(env).data)
        if project.plans.filter(env=env).exists():
            raise BusinessError('该环境已被测试计划引用，不能删除')
        name = env.name
        env.delete()
        if not project.environments.filter(is_default=True).exists():
            first = project.environments.first()
            if first:
                first.is_default = True
                first.save(update_fields=['is_default'])
        log_operation(request, self.audit_module, '删除测试环境', f'{project.code}:{name}')
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get'], url_path='stats')
    def stats(self, request, pk=None):
        project = self.get_object()
        return Response({
            'members': project.members.count(),
            'environments': project.environments.count(),
            'pages': project.pages.count(),
            'cases': project.cases.count(),
            'suites': project.suites.count(),
            'plans': project.plans.count(),
            'tasks': project.tasks.count(),
            'reports': project.reports.count(),
        })

    @action(detail=True, methods=['get'], url_path='export-bundle')
    def export_bundle(self, request, pk=None):
        """导出项目报告文档集：index.html 总体报告 + 每任务子报告 HTML（ZIP）。"""
        project = self.get_object()
        zip_bytes, filename = export_project_bundle(project)
        log_operation(request, self.audit_module, '导出报告集', project.name, f'{len(zip_bytes)} 字节')
        return build_download_response(zip_bytes, filename, 'application/zip')


# ==========================================================================
# POM 页面对象
# ==========================================================================
class PomPageViewSet(ProjectRoleGuardMixin, BaseModelViewSetMixin, viewsets.ModelViewSet):
    serializer_class = PomPageSerializer
    audit_module = '页面对象'
    perm_map = {
        'list': 'project:view', 'retrieve': 'project:view', 'create': 'project:view',
        'update': 'project:view', 'partial_update': 'project:view', 'destroy': 'project:view',
        'elements': 'project:view', 'element_detail': 'project:view',
        'page_actions': 'project:view', 'page_action_detail': 'project:view',
        'versions': 'project:view', 'version_detail': 'project:view',
        'compare_versions': 'project:view', 'rollback': 'project:view',
        'probe': 'project:view', 'export_code': 'project:view',
    }

    def get_queryset(self):
        qs = scope_queryset(self.request.user, PomPage.objects.select_related('project', 'created_by'))
        p = self.request.query_params
        if p.get('project'):
            qs = qs.filter(project_id=p.get('project'))
        if p.get('keyword'):
            qs = qs.filter(Q(name__icontains=p.get('keyword')) | Q(class_name__icontains=p.get('keyword')) |
                           Q(route__icontains=p.get('keyword')))
        if p.get('status'):
            qs = qs.filter(status=p.get('status'))
        if p.get('module'):
            qs = qs.filter(module=p.get('module'))
        return qs.order_by('-id')

    def _validate_page_payload(self, project, data, instance=None):
        class_name = str(data.get('class_name', getattr(instance, 'class_name', ''))).strip()
        if not re.match(r'^[A-Za-z_][A-Za-z0-9_]{1,63}$', class_name):
            raise BusinessError('类名须以字母或下划线开头，仅包含字母、数字、下划线')
        qs = PomPage.objects.filter(project=project, class_name=class_name)
        if instance:
            qs = qs.exclude(id=instance.id)
        if qs.exists():
            raise BusinessError('项目内已存在相同类名的页面对象')
        name = str(data.get('name', getattr(instance, 'name', ''))).strip()
        if not name:
            raise BusinessError('页面名称不能为空')
        route = str(data.get('route', getattr(instance, 'route', ''))).strip()
        if not route:
            raise BusinessError('页面路由不能为空')
        status_val = str(data.get('status', getattr(instance, 'status', 'enabled')))
        if status_val not in ('enabled', 'disabled'):
            raise BusinessError('状态值不合法')
        return {'name': name, 'class_name': class_name, 'route': route, 'status': status_val,
                'module': str(data.get('module', getattr(instance, 'module', '')) or '').strip(),
                'description': str(data.get('description', getattr(instance, 'description', '')) or '')[:255]}

    def create(self, request):
        project = _get_project(request.data.get('project'))
        ensure_project_access(request.user, project.id)
        ensure_writable(project)
        fields = self._validate_page_payload(project, request.data)
        page = PomPage.objects.create(project=project, created_by=request.user, **fields)
        take_page_snapshot(page, request.user, '初始版本')
        log_operation(request, self.audit_module, '新增页面对象', f'{page.class_name}({page.name})')
        return Response(PomPageSerializer(page).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        page = self.get_object()
        ensure_writable(page.project)
        fields = self._validate_page_payload(page.project, request.data, instance=page)
        for k, v in fields.items():
            setattr(page, k, v)
        page.save()
        take_page_snapshot(page, request.user, str(request.data.get('summary') or '修改页面属性'))
        log_operation(request, self.audit_module, '修改页面对象', f'{page.class_name}({page.name})')
        return Response(PomPageSerializer(page).data)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        page = self.get_object()
        ensure_writable(page.project)
        desc = f'{page.class_name}({page.name})'
        page.delete()
        log_operation(request, self.audit_module, '删除页面对象', desc)
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ---- 元素 ----
    def _get_element(self, page, element_id):
        element = page.elements.filter(id=element_id).first()
        if not element:
            raise BusinessError('页面元素不存在', status_code=404)
        return element

    @action(detail=True, methods=['get', 'post'], url_path='elements')
    def elements(self, request, pk=None):
        page = self.get_object()
        if request.method == 'GET':
            return Response(PomElementSerializer(page.elements.all(), many=True).data)
        if not request.user.has_perm_code('pom:edit'):
            raise BusinessError('无权限编辑页面对象', status_code=403)
        ensure_writable(page.project)
        s = PomElementSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if page.elements.filter(name=s.validated_data['name']).exists():
            raise BusinessError('该页面下已存在同名元素')
        seq = s.validated_data.get('seq') or (page.elements.count() + 1)
        element = s.save(page=page, seq=seq)
        take_page_snapshot(page, request.user, f'新增元素 {element.name}')
        log_operation(request, self.audit_module, '新增页面元素', f'{page.class_name}.{element.name}')
        return Response(PomElementSerializer(element).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['put', 'delete'], url_path=r'elements/(?P<element_id>[^/.]+)')
    def element_detail(self, request, pk=None, element_id=None):
        page = self.get_object()
        ensure_writable(page.project)
        element = self._get_element(page, element_id)
        if request.method == 'PUT':
            data = request.data
            new_name = str(data.get('name', element.name)).strip()
            if not new_name:
                raise BusinessError('元素名称不能为空')
            if page.elements.filter(name=new_name).exclude(id=element.id).exists():
                raise BusinessError('该页面下已存在同名元素')
            if data.get('locator_type') and data.get('locator_type') not in dict(PomElement.LOCATOR_CHOICES):
                raise BusinessError('定位方式不合法')
            if data.get('wait_condition') and data.get('wait_condition') not in dict(PomElement.WAIT_CHOICES):
                raise BusinessError('等待策略不合法')
            if str(data.get('locator_value', element.locator_value)).strip() == '':
                raise BusinessError('定位表达式不能为空')
            element.name = new_name
            for field in ('locator_type', 'locator_value', 'wait_condition', 'description'):
                if field in data:
                    setattr(element, field, str(data.get(field) or '').strip() if field != 'description' else str(data.get(field) or ''))
            if 'wait_timeout' in data:
                try:
                    t = int(data.get('wait_timeout'))
                except (TypeError, ValueError):
                    raise BusinessError('等待超时须为 1-120 之间的整数')
                if t < 1 or t > 120:
                    raise BusinessError('等待超时须在 1-120 秒之间')
                element.wait_timeout = t
            if 'seq' in data:
                try:
                    element.seq = int(data.get('seq') or 0)
                except (TypeError, ValueError):
                    raise BusinessError('排序号须为整数')
            element.save()
            take_page_snapshot(page, request.user, f'修改元素 {element.name}')
            log_operation(request, self.audit_module, '修改页面元素', f'{page.class_name}.{element.name}')
            return Response(PomElementSerializer(element).data)
        name = element.name
        element.delete()
        take_page_snapshot(page, request.user, f'删除元素 {name}')
        log_operation(request, self.audit_module, '删除页面元素', f'{page.class_name}.{name}')
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ---- 页面动作 ----
    def _save_action_steps(self, action_obj, page, steps_payload):
        if not isinstance(steps_payload, list):
            raise BusinessError('steps 须为数组')
        validated = [validate_action_step_payload(s, page) for s in steps_payload]
        action_obj.steps.all().delete()
        for idx, item in enumerate(validated, start=1):
            PomActionStep.objects.create(action=action_obj, seq=item['seq'] or idx, **{
                k: item[k] for k in ('element', 'operation', 'params', 'description')
            })

    @action(detail=True, methods=['get', 'post'], url_path='page-actions')
    def page_actions(self, request, pk=None):
        page = self.get_object()
        if request.method == 'GET':
            return Response(PomActionSerializer(page.actions.all(), many=True).data)
        if not request.user.has_perm_code('pom:edit'):
            raise BusinessError('无权限编辑页面对象', status_code=403)
        ensure_writable(page.project)
        name = str(request.data.get('name', '')).strip()
        if not name:
            raise BusinessError('动作名称不能为空')
        if page.actions.filter(name=name).exists():
            raise BusinessError('该页面下已存在同名动作')
        raw_seq = request.data.get('seq')
        try:
            seq_val = int(raw_seq) if raw_seq not in (None, '') else page.actions.count() + 1
        except (TypeError, ValueError):
            raise BusinessError('排序号须为整数')
        action_obj = PomAction.objects.create(
            page=page, name=name, description=str(request.data.get('description', '') or ''),
            seq=seq_val,
        )
        try:
            self._save_action_steps(action_obj, page, request.data.get('steps') or [])
        except BusinessError:
            action_obj.delete()
            raise
        take_page_snapshot(page, request.user, f'新增动作 {name}')
        log_operation(request, self.audit_module, '新增页面动作', f'{page.class_name}.{name}')
        return Response(PomActionSerializer(action_obj).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['put', 'delete'], url_path=r'page-actions/(?P<action_id>[^/.]+)')
    def page_action_detail(self, request, pk=None, action_id=None):
        page = self.get_object()
        ensure_writable(page.project)
        action_obj = page.actions.filter(id=action_id).first()
        if not action_obj:
            raise BusinessError('页面动作不存在', status_code=404)
        if request.method == 'PUT':
            data = request.data
            new_name = str(data.get('name', action_obj.name)).strip()
            if not new_name:
                raise BusinessError('动作名称不能为空')
            if page.actions.filter(name=new_name).exclude(id=action_obj.id).exists():
                raise BusinessError('该页面下已存在同名动作')
            action_obj.name = new_name
            if 'description' in data:
                action_obj.description = str(data.get('description') or '')
            if 'seq' in data:
                try:
                    action_obj.seq = int(data.get('seq') or 0)
                except (TypeError, ValueError):
                    raise BusinessError('排序号须为整数')
            action_obj.save()
            if 'steps' in data:
                self._save_action_steps(action_obj, page, data.get('steps') or [])
            take_page_snapshot(page, request.user, f'修改动作 {action_obj.name}')
            log_operation(request, self.audit_module, '修改页面动作', f'{page.class_name}.{action_obj.name}')
            return Response(PomActionSerializer(action_obj).data)
        name = action_obj.name
        action_obj.delete()
        take_page_snapshot(page, request.user, f'删除动作 {name}')
        log_operation(request, self.audit_module, '删除页面动作', f'{page.class_name}.{name}')
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ---- 版本 ----
    @action(detail=True, methods=['get'], url_path='versions')
    def versions(self, request, pk=None):
        page = self.get_object()
        qs = page.versions.select_related('created_by').all().order_by('-version')
        return Response(PomPageVersionSerializer(qs, many=True).data)

    @action(detail=True, methods=['get'], url_path=r'versions/(?P<version>[^/.]+)')
    def version_detail(self, request, pk=None, version=None):
        page = self.get_object()
        ver = page.versions.filter(version=version).first()
        if not ver:
            raise BusinessError('版本不存在', status_code=404)
        return Response(PomPageVersionDetailSerializer(ver).data)

    @action(detail=True, methods=['get'], url_path='versions-compare')
    def compare_versions(self, request, pk=None):
        page = self.get_object()
        a = request.query_params.get('a')
        b = request.query_params.get('b')
        va = page.versions.filter(version=a).first()
        vb = page.versions.filter(version=b).first()
        if not va or not vb:
            raise BusinessError('请选择要对比的两个版本')
        diff = compare_snapshots(va.snapshot, vb.snapshot)
        return Response({'base': int(a), 'target': int(b), 'diff': diff})

    @action(detail=True, methods=['post'], url_path='rollback')
    def rollback(self, request, pk=None):
        page = self.get_object()
        ensure_writable(page.project)
        version = request.data.get('version')
        target = page.versions.filter(version=version).first()
        if not target:
            raise BusinessError('目标版本不存在')
        snap = target.snapshot or {}
        pdata = snap.get('page', {})
        with transaction.atomic():
            page.name = pdata.get('name', page.name)
            page.module = pdata.get('module', '')
            page.route = pdata.get('route', page.route)
            page.description = pdata.get('description', '')
            page.status = pdata.get('status', page.status)
            page.save()
            # 元素：按名称就地更新/新增/删除，尽量保留原有元素 id
            existing = {e.name: e for e in page.elements.all()}
            keep_names = set()
            for idx, item in enumerate(snap.get('elements', []), start=1):
                name = item.get('name')
                if not name:
                    continue
                keep_names.add(name)
                obj = existing.get(name) or PomElement(page=page, name=name)
                obj.locator_type = item.get('locator_type', 'css')
                obj.locator_value = item.get('locator_value', '')
                obj.wait_condition = item.get('wait_condition', 'visible')
                obj.wait_timeout = item.get('wait_timeout', 10)
                obj.description = item.get('description', '')
                obj.seq = item.get('seq', idx)
                obj.save()
            page.elements.exclude(name__in=keep_names).delete() if keep_names else page.elements.all().delete()
            # 动作：按名称就地更新并重建步骤，尽量保留原有动作 id 供用例步骤引用
            elem_map = {e.name: e for e in page.elements.all()}
            existing_actions = {a.name: a for a in page.actions.all()}
            keep_actions = set()
            for idx, aitem in enumerate(snap.get('actions', []), start=1):
                aname = aitem.get('name', f'动作{idx}')
                keep_actions.add(aname)
                act = existing_actions.get(aname) or PomAction(page=page, name=aname)
                act.description = aitem.get('description', '')
                act.seq = aitem.get('seq', idx)
                act.save()
                act.steps.all().delete()
                for sidx, s in enumerate(aitem.get('steps', []), start=1):
                    el = elem_map.get(s.get('element_name'))
                    PomActionStep.objects.create(
                        action=act, element=el, operation=s.get('operation', 'click'),
                        params=s.get('params') or {}, description=s.get('description', ''),
                        seq=s.get('seq', sidx))
            if keep_actions:
                page.actions.exclude(name__in=keep_actions).delete()
            else:
                page.actions.all().delete()
            new_ver = take_page_snapshot(page, request.user, f'回滚至 v{version}')
        log_operation(request, self.audit_module, '回滚页面对象版本', f'{page.class_name} -> v{version}',
                      f'生成新版本 v{new_ver.version}')
        return Response(PomPageSerializer(page).data)

    @action(detail=True, methods=['post'], url_path='probe')
    def probe(self, request, pk=None):
        page = self.get_object()
        ensure_writable(page.project)
        env_id = request.data.get('env_id')
        if env_id:
            env = page.project.environments.filter(id=env_id).first()
        else:
            env = page.project.environments.filter(is_default=True).first() or page.project.environments.first()
        if not env:
            raise BusinessError('请先为项目配置测试环境')
        element_ids = request.data.get('element_ids') or None
        from apps.tasks.probe import parse_cookie_str, probe_page_elements
        cookies = parse_cookie_str(request.data.get('cookies'))
        results = probe_page_elements(page, env, element_ids, cookies)
        log_operation(request, self.audit_module, '元素在线探测', f'{page.class_name}',
                      f'环境 {env.name}，共 {len(results)} 个元素')
        return Response({'env': env.name, 'results': results})

    @action(detail=True, methods=['get'], url_path='export-code')
    def export_code(self, request, pk=None):
        page = self.get_object()
        code = export_page_code(page)
        return Response({'filename': f'{page.class_name}.py', 'code': code})


# ==========================================================================
# 测试用例
# ==========================================================================
class TestCaseViewSet(ProjectRoleGuardMixin, BaseModelViewSetMixin, viewsets.ModelViewSet):
    serializer_class = TestCaseListSerializer
    audit_module = '测试用例'
    perm_map = {
        'list': 'project:view', 'retrieve': 'project:view', 'create': 'project:view',
        'update': 'project:view', 'partial_update': 'project:view', 'destroy': 'project:view',
        'debug': 'project:view', 'export': 'project:view', 'import_cases': 'project:view',
        'template': 'project:view',
    }

    def get_queryset(self):
        qs = scope_queryset(self.request.user,
                            TestCase.objects.select_related('project', 'created_by').prefetch_related('steps__page'))
        p = self.request.query_params
        if p.get('project'):
            qs = qs.filter(project_id=p.get('project'))
        if p.get('keyword'):
            qs = qs.filter(Q(code__icontains=p.get('keyword')) | Q(name__icontains=p.get('keyword')) |
                           Q(module__icontains=p.get('keyword')))
        if p.get('priority'):
            qs = qs.filter(priority=p.get('priority'))
        if p.get('status'):
            qs = qs.filter(status=p.get('status'))
        return qs.order_by('-id')

    def retrieve(self, request, *args, **kwargs):
        return Response(TestCaseDetailSerializer(self.get_object()).data)

    def _validate_case_fields(self, project, data, instance=None):
        code = str(data.get('code', getattr(instance, 'code', ''))).strip()
        name = str(data.get('name', getattr(instance, 'name', ''))).strip()
        if not code or not name:
            raise BusinessError('用例编号与名称不能为空')
        qs = TestCase.objects.filter(project=project, code=code)
        if instance:
            qs = qs.exclude(id=instance.id)
        if qs.exists():
            raise BusinessError('项目内已存在相同编号的用例')
        priority = str(data.get('priority', getattr(instance, 'priority', 'P1')))
        if priority not in ('P0', 'P1', 'P2', 'P3'):
            raise BusinessError('优先级不合法')
        status_val = str(data.get('status', getattr(instance, 'status', 'enabled')))
        if status_val not in ('enabled', 'disabled'):
            raise BusinessError('状态值不合法')
        return {
            'code': code, 'name': name, 'priority': priority, 'status': status_val,
            'module': str(data.get('module', getattr(instance, 'module', '')) or '').strip(),
            'preconditions': str(data.get('preconditions', getattr(instance, 'preconditions', '')) or ''),
            'description': str(data.get('description', getattr(instance, 'description', '')) or ''),
            'tags': str(data.get('tags', getattr(instance, 'tags', '')) or '')[:255],
        }

    def _create_steps(self, case, steps_payload):
        if not isinstance(steps_payload, list):
            raise BusinessError('steps 须为数组')
        validated = []
        for idx, s in enumerate(steps_payload, start=1):
            item = validate_step_payload(s, case.project_id)
            item['seq'] = s.get('seq') or idx
            validated.append(item)
        for item in validated:
            TestStep.objects.create(case=case, **{k: item[k] for k in (
                'page', 'element', 'action', 'operation', 'params', 'assertion', 'description', 'seq')})
        return len(validated)

    def create(self, request):
        project = _get_project(request.data.get('project'))
        ensure_project_access(request.user, project.id)
        ensure_writable(project)
        fields = self._validate_case_fields(project, request.data)
        with transaction.atomic():
            case = TestCase.objects.create(project=project, created_by=request.user, **fields)
            n = self._create_steps(case, request.data.get('steps') or [])
        log_operation(request, self.audit_module, '新增用例', f'{case.code} {case.name}', f'步骤 {n} 个')
        return Response(TestCaseDetailSerializer(case).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        case = self.get_object()
        ensure_writable(case.project)
        kwargs.pop('partial', None)
        fields = self._validate_case_fields(case.project, request.data, instance=case)
        with transaction.atomic():
            for k, v in fields.items():
                setattr(case, k, v)
            case.save()
            if 'steps' in request.data:
                case.steps.all().delete()
                self._create_steps(case, request.data.get('steps') or [])
        log_operation(request, self.audit_module, '修改用例', f'{case.code} {case.name}')
        return Response(TestCaseDetailSerializer(case).data)

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        case = self.get_object()
        ensure_writable(case.project)
        desc = f'{case.code} {case.name}'
        case.delete()
        log_operation(request, self.audit_module, '删除用例', desc)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='debug')
    def debug(self, request, pk=None):
        case = self.get_object()
        env_id = request.data.get('env_id')
        env = case.project.environments.filter(id=env_id).first() if env_id else (
            case.project.environments.filter(is_default=True).first() or case.project.environments.first())
        if not env:
            raise BusinessError('请先为项目配置测试环境')
        from apps.tasks.services import submit_case_debug
        task = submit_case_debug(case, env, request.user)
        log_operation(request, self.audit_module, '用例调试运行', f'{case.code} {case.name}', f'任务 #{task.id}')
        return Response({'task_id': task.id, 'task_name': task.name}, status=status.HTTP_201_CREATED)

    # ------------------------------ 导入导出 ------------------------------
    def _case_export_dict(self, case):
        steps = []
        for s in case.steps.select_related('page', 'element', 'action').order_by('seq', 'id'):
            steps.append({
                'seq': s.seq, 'operation': s.operation,
                'page': s.page.class_name if s.page else '',
                'element': s.element.name if s.element else '',
                'action': s.action.name if s.action else '',
                'params': s.params or {}, 'assertion': s.assertion or {},
                'description': s.description,
            })
        return {'code': case.code, 'name': case.name, 'module': case.module, 'priority': case.priority,
                'preconditions': case.preconditions, 'description': case.description,
                'tags': case.tags, 'status': case.status, 'steps': steps}

    @action(detail=False, methods=['get'], url_path='export')
    def export(self, request):
        p = request.query_params
        ids = p.get('ids')
        fmt = (p.get('fmt') or 'json').lower()
        qs = scope_queryset(request.user, TestCase.objects.all())
        if p.get('project'):
            qs = qs.filter(project_id=p.get('project'))
        if ids:
            try:
                id_list = [int(x) for x in ids.split(',') if x.strip()]
            except ValueError:
                raise BusinessError('ids 参数不合法')
            qs = qs.filter(id__in=id_list)
        cases = list(qs.order_by('id'))
        if not cases:
            raise BusinessError('没有可导出的用例')
        project = _get_project(p.get('project') or cases[0].project_id)
        payload = {'version': 1, 'project': project.code,
                   'cases': [self._case_export_dict(c) for c in cases]}
        log_operation(request, self.audit_module, '导出用例', project.code, f'{len(cases)} 条，格式 {fmt}')
        if fmt == 'xlsx':
            from openpyxl import Workbook
            wb = Workbook()
            ws1 = wb.active
            ws1.title = '用例'
            ws1.append(['用例编号', '用例名称', '模块', '优先级', '前置条件', '描述', '标签', '状态'])
            ws2 = wb.create_sheet('步骤')
            ws2.append(['用例编号', '序号', '操作', '页面', '元素', '动作', '参数', '断言', '步骤描述'])
            for c in payload['cases']:
                ws1.append([c['code'], c['name'], c['module'], c['priority'], c['preconditions'],
                            c['description'], c['tags'], c['status']])
                for s in c['steps']:
                    ws2.append([c['code'], s['seq'], s['operation'], s['page'], s['element'], s['action'],
                                json.dumps(s['params'], ensure_ascii=False),
                                json.dumps(s['assertion'], ensure_ascii=False), s['description']])
            buf = io.BytesIO()
            wb.save(buf)
            return build_download_response(buf.getvalue(), f'用例导出_{project.code}.xlsx',
                                           'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        content = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
        return build_download_response(content, f'用例导出_{project.code}.json', 'application/json')

    def _parse_import_file(self, upload):
        name = upload.name.lower()
        if name.endswith('.json'):
            try:
                data = json.loads(upload.read().decode('utf-8-sig'))
            except Exception:
                raise BusinessError('JSON 文件解析失败')
            return data.get('cases') if isinstance(data, dict) else data
        if name.endswith('.xlsx'):
            from openpyxl import load_workbook
            try:
                wb = load_workbook(io.BytesIO(upload.read()), data_only=True)
            except Exception:
                raise BusinessError('XLSX 文件解析失败')
            if '用例' not in wb.sheetnames:
                raise BusinessError('XLSX 缺少“用例”工作表')
            ws1 = wb['用例']
            rows = list(ws1.iter_rows(values_only=True))
            if not rows:
                raise BusinessError('“用例”工作表为空')
            headers = [str(h).strip() if h is not None else '' for h in rows[0]]
            idx = {h: i for i, h in enumerate(headers)}
            missing = [h for h in ('用例编号', '用例名称') if h not in idx]
            if missing:
                raise BusinessError(
                    f'“用例”工作表缺少必需列：{"、".join(missing)}'
                    f'（当前表头：{"、".join(h for h in headers if h) or "空"}；建议先导出 XLSX 模板再填写）')
            cases = []
            case_map = {}
            for r in rows[1:]:
                if r is None or all(c is None or str(c).strip() == '' for c in r):
                    continue
                code = str(r[idx['用例编号']] or '').strip()
                if not code:
                    continue
                item = {
                    'code': code, 'name': str(r[idx['用例名称']] or '').strip(),
                    'module': str(r[idx.get('模块', 0)] or '').strip() if '模块' in idx else '',
                    'priority': str(r[idx.get('优先级', 0)] or 'P1').strip() if '优先级' in idx else 'P1',
                    'preconditions': str(r[idx.get('前置条件', 0)] or '') if '前置条件' in idx else '',
                    'description': str(r[idx.get('描述', 0)] or '') if '描述' in idx else '',
                    'tags': str(r[idx.get('标签', 0)] or '') if '标签' in idx else '',
                    'status': str(r[idx.get('状态', 0)] or 'enabled').strip() if '状态' in idx else 'enabled',
                    'steps': [],
                }
                cases.append(item)
                case_map[code] = item
            if '步骤' in wb.sheetnames:
                ws2 = wb['步骤']
                srows = list(ws2.iter_rows(values_only=True))
                if srows:
                    sh = [str(h).strip() if h is not None else '' for h in srows[0]]
                    si = {h: i for i, h in enumerate(sh)}
                    s_missing = [h for h in ('用例编号', '操作') if h not in si]
                    if s_missing:
                        raise BusinessError(
                            f'“步骤”工作表缺少必需列：{"、".join(s_missing)}'
                            f'（当前表头：{"、".join(h for h in sh if h) or "空"}）')

                    def cell(row, key):
                        i = si.get(key)
                        return row[i] if i is not None and i < len(row) else None

                    for rno, r in enumerate(srows[1:], start=2):
                        if r is None or all(c is None or str(c).strip() == '' for c in r):
                            continue
                        code = str(cell(r, '用例编号') or '').strip()
                        if code not in case_map:
                            continue
                        try:
                            seq_no = int(cell(r, '序号') or 0)
                        except (TypeError, ValueError):
                            raise BusinessError(f'“步骤”工作表第 {rno} 行的“序号”不是数字: {cell(r, "序号")}')
                        item = {
                            'seq': seq_no,
                            'operation': str(cell(r, '操作') or '').strip(),
                            'page': str(cell(r, '页面') or '').strip(),
                            'element': str(cell(r, '元素') or '').strip(),
                            'action': str(cell(r, '动作') or '').strip(),
                            'params': cell(r, '参数') or '{}',
                            'assertion': cell(r, '断言') or '{}',
                            'description': str(cell(r, '步骤描述') or ''),
                        }
                        case_map[code]['steps'].append(item)
            return cases
        raise BusinessError('仅支持 .json 或 .xlsx 文件')

    @action(detail=False, methods=['post'], url_path='import')
    def import_cases(self, request):
        project = _get_project(request.data.get('project'))
        ensure_project_access(request.user, project.id)
        ensure_writable(project)
        upload = request.FILES.get('file')
        if not upload:
            raise BusinessError('请上传导入文件')
        if upload.size > 10 * 1024 * 1024:
            raise BusinessError('文件不能超过 10 MB')
        raw_cases = self._parse_import_file(upload)
        if not isinstance(raw_cases, list) or not raw_cases:
            raise BusinessError('导入文件中没有用例数据')
        if len(raw_cases) > 500:
            raise BusinessError('单次导入不超过 500 条用例')

        pages = {p.class_name: p for p in project.pages.all()}
        pages_by_name = {p.name: p for p in project.pages.all()}
        elements_by_page = {}
        actions_by_page = {}
        for p in project.pages.prefetch_related('elements', 'actions'):
            elements_by_page[p.id] = {e.name: e for e in p.elements.all()}
            actions_by_page[p.id] = {a.name: a for a in p.actions.all()}

        failed = []
        prepared = []
        seen_codes = set()
        for idx, c in enumerate(raw_cases, start=1):
            code = str(c.get('code') or '').strip()
            try:
                if not code or not str(c.get('name') or '').strip():
                    raise BusinessError('用例编号或名称为空')
                if code in seen_codes or TestCase.objects.filter(project=project, code=code).exists():
                    raise BusinessError(f'用例编号已存在: {code}')
                if str(c.get('priority') or 'P1') not in ('P0', 'P1', 'P2', 'P3'):
                    raise BusinessError('优先级不合法')
                steps = []
                for sidx, s in enumerate(c.get('steps') or [], start=1):
                    if not isinstance(s, dict):
                        raise BusinessError(f'第 {sidx} 个步骤格式错误')
                    params = s.get('params') or {}
                    assertion = s.get('assertion') or {}
                    if isinstance(params, str):
                        try:
                            params = json.loads(params) if params.strip() else {}
                        except Exception:
                            raise BusinessError(f'步骤 {sidx} 参数不是合法 JSON')
                    if isinstance(assertion, str):
                        try:
                            assertion = json.loads(assertion) if assertion.strip() else {}
                        except Exception:
                            raise BusinessError(f'步骤 {sidx} 断言不是合法 JSON')
                    page_key = str(s.get('page') or '').strip()
                    page = pages.get(page_key) or pages_by_name.get(page_key) if page_key else None
                    if page_key and not page:
                        raise BusinessError(f'步骤 {sidx} 引用的页面对象不存在: {page_key}')
                    element = None
                    el_name = str(s.get('element') or '').strip()
                    if el_name:
                        if not page:
                            raise BusinessError(f'步骤 {sidx} 指定了元素但未指定页面')
                        element = elements_by_page.get(page.id, {}).get(el_name)
                        if not element:
                            raise BusinessError(f'步骤 {sidx} 引用的元素不存在: {page.class_name}.{el_name}')
                    action_obj = None
                    act_name = str(s.get('action') or '').strip()
                    if act_name:
                        if not page:
                            raise BusinessError(f'步骤 {sidx} 指定了动作但未指定页面')
                        action_obj = actions_by_page.get(page.id, {}).get(act_name)
                        if not action_obj:
                            raise BusinessError(f'步骤 {sidx} 引用的页面动作不存在: {page.class_name}.{act_name}')
                    norm, = (validate_step_payload({
                        'operation': s.get('operation'), 'page': page.id if page else None,
                        'element': element.id if element else None, 'action': action_obj.id if action_obj else None,
                        'params': params, 'assertion': assertion,
                        'description': s.get('description', ''), 'seq': s.get('seq') or sidx,
                    }, project.id),)
                    steps.append(norm)
                seen_codes.add(code)
                prepared.append(({
                    'code': code, 'name': str(c.get('name')).strip(),
                    'module': str(c.get('module') or '').strip(),
                    'priority': str(c.get('priority') or 'P1'),
                    'preconditions': str(c.get('preconditions') or ''),
                    'description': str(c.get('description') or ''),
                    'tags': str(c.get('tags') or '')[:255],
                    'status': str(c.get('status') or 'enabled'),
                }, steps))
            except BusinessError as exc:
                failed.append({'row': idx, 'code': code, 'reason': str(exc.detail)})

        if failed:
            log_operation(request, self.audit_module, '导入用例失败', project.code,
                          f'失败 {len(failed)} 条：' + '; '.join(f"{f['code']}: {f['reason']}" for f in failed[:5]))
            return Response({'success_count': 0, 'failed': failed}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            for fields, steps in prepared:
                case = TestCase.objects.create(project=project, created_by=request.user, **fields)
                for item in steps:
                    TestStep.objects.create(case=case, **{k: item[k] for k in (
                        'page', 'element', 'action', 'operation', 'params', 'assertion', 'description', 'seq')})
        log_operation(request, self.audit_module, '导入用例', project.code, f'成功 {len(prepared)} 条')
        return Response({'success_count': len(prepared), 'failed': []})

    @action(detail=False, methods=['get'], url_path='template')
    def template(self, request):
        from openpyxl import Workbook
        wb = Workbook()
        ws1 = wb.active
        ws1.title = '用例'
        ws1.append(['用例编号', '用例名称', '模块', '优先级', '前置条件', '描述', '标签', '状态'])
        ws1.append(['DEMO-001', '示例用例，填写后请删除本行', '示例模块', 'P1', '无', '示例描述', '示例标签', 'enabled'])
        ws2 = wb.create_sheet('步骤')
        ws2.append(['用例编号', '序号', '操作', '页面', '元素', '动作', '参数', '断言', '步骤描述'])
        ws2.append(['DEMO-001', 1, 'wait', '', '', '', '{"seconds": 1}', '{}', '等待 1 秒'])
        ws2.append(['DEMO-001', 2, 'assert', '', '', '', '{}',
                    '{"type": "url_contains", "value": "example"}', '断言 URL 包含 example'])
        ws3 = wb.create_sheet('填写说明')
        ws3.append(['项目', '说明'])
        ws3.append(['用例工作表', '用例编号、用例名称为必填；优先级取值 P0/P1/P2/P3；状态取值 enabled/disabled；标签多个用逗号分隔'])
        ws3.append(['步骤工作表', '用例编号须与用例工作表对应；同一用例按序号从小到大执行；页面、元素、动作须已在本项目页面对象中创建（填名称或类名）'])
        ws3.append(['参数 / 断言', '填写 JSON 文本'])
        ws3.append(['open_page', '打开页面，须指定页面'])
        ws3.append(['inject_cookies', '注入Cookie，参数 cookies（格式 名=值;名2=值2），可选 url'])
        ws3.append(['click / clear / hover', '元素操作，须指定页面与元素'])
        ws3.append(['input / select', '元素操作，须指定页面与元素，参数 value'])
        ws3.append(['press_key', '元素操作，须指定页面与元素，参数 key（如 ENTER）'])
        ws3.append(['wait', '等待，参数 seconds（0-60）'])
        ws3.append(['refresh / back', '刷新页面 / 后退，无需其他字段'])
        ws3.append(['execute_action', '调用页面动作，须指定页面与动作'])
        ws3.append(['assert', '断言，断言列形如 {"type": "url_contains", "value": "xxx"}；type 可选 element_visible、element_exists、text_equals、text_contains、value_equals、url_contains、title_contains'])
        ws3.append(['限制', '单次导入不超过 500 条；用例编号不能与项目内已有编号重复；支持 .xlsx 与 .json（结构同导出 JSON）'])
        buf = io.BytesIO()
        wb.save(buf)
        return build_download_response(buf.getvalue(), '用例导入模板.xlsx',
                                       'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


# ==========================================================================
# 套件
# ==========================================================================
class TestSuiteViewSet(ProjectRoleGuardMixin, BaseModelViewSetMixin, viewsets.ModelViewSet):
    serializer_class = TestSuiteSerializer
    audit_module = '测试套件'
    perm_map = {
        'list': 'project:view', 'retrieve': 'project:view', 'create': 'project:view',
        'update': 'project:view', 'partial_update': 'project:view', 'destroy': 'project:view',
        'cases': 'project:view',
    }

    def get_queryset(self):
        qs = scope_queryset(self.request.user, TestSuite.objects.select_related('project', 'created_by'))
        p = self.request.query_params
        if p.get('project'):
            qs = qs.filter(project_id=p.get('project'))
        if p.get('keyword'):
            qs = qs.filter(name__icontains=p.get('keyword'))
        return qs.order_by('-id')

    def _set_cases(self, suite, case_ids):
        if not isinstance(case_ids, list):
            raise BusinessError('case_ids 须为数组')
        try:
            ids = [int(x) for x in case_ids]
        except (TypeError, ValueError):
            raise BusinessError('case_ids 须为整数数组')
        if len(set(ids)) != len(ids):
            raise BusinessError('套件中存在重复用例')
        cases = {c.id: c for c in TestCase.objects.filter(id__in=ids)}
        if len(cases) != len(ids):
            raise BusinessError('存在无效的用例')
        for c in cases.values():
            if c.project_id != suite.project_id:
                raise BusinessError(f'用例“{c.name}”不属于当前项目')
        SuiteCase.objects.filter(suite=suite).delete()
        SuiteCase.objects.bulk_create([SuiteCase(suite=suite, case=cases[cid], seq=i) for i, cid in enumerate(ids, 1)])

    def create(self, request):
        project = _get_project(request.data.get('project'))
        ensure_project_access(request.user, project.id)
        ensure_writable(project)
        name = str(request.data.get('name', '')).strip()
        if not name:
            raise BusinessError('套件名称不能为空')
        if project.suites.filter(name=name).exists():
            raise BusinessError('项目内已存在同名套件')
        with transaction.atomic():
            suite = TestSuite.objects.create(project=project, name=name,
                                             description=str(request.data.get('description', '') or ''),
                                             created_by=request.user)
            self._set_cases(suite, request.data.get('case_ids') or [])
        log_operation(request, self.audit_module, '新增套件', f'{project.code}:{name}')
        return Response(TestSuiteSerializer(suite).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        suite = self.get_object()
        ensure_writable(suite.project)
        data = request.data
        if 'name' in data:
            name = str(data.get('name') or '').strip()
            if not name:
                raise BusinessError('套件名称不能为空')
            if suite.project.suites.filter(name=name).exclude(id=suite.id).exists():
                raise BusinessError('项目内已存在同名套件')
            suite.name = name
        if 'description' in data:
            suite.description = str(data.get('description') or '')
        suite.save()
        if 'case_ids' in data:
            self._set_cases(suite, data.get('case_ids') or [])
        log_operation(request, self.audit_module, '修改套件', f'{suite.project.code}:{suite.name}')
        return Response(TestSuiteSerializer(suite).data)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        suite = self.get_object()
        ensure_writable(suite.project)
        if suite.plans.exists():
            raise BusinessError('套件已被测试计划引用，请先删除相关计划')
        desc = f'{suite.project.code}:{suite.name}'
        suite.delete()
        log_operation(request, self.audit_module, '删除套件', desc)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get', 'put'], url_path='cases')
    def cases(self, request, pk=None):
        suite = self.get_object()
        if request.method == 'GET':
            result = []
            for sc in suite.suite_cases.select_related('case', 'case__project').order_by('seq', 'id'):
                item = TestCaseListSerializer(sc.case).data
                item['seq'] = sc.seq
                result.append(item)
            return Response(result)
        if not request.user.has_perm_code('suite:edit'):
            raise BusinessError('无权限编辑套件', status_code=403)
        ensure_writable(suite.project)
        self._set_cases(suite, request.data.get('case_ids') or [])
        log_operation(request, self.audit_module, '调整套件用例', f'{suite.project.code}:{suite.name}',
                      f'共 {len(request.data.get("case_ids") or [])} 条')
        return Response(TestSuiteSerializer(suite).data)


# ==========================================================================
# 测试计划
# ==========================================================================
class TestPlanViewSet(ProjectRoleGuardMixin, BaseModelViewSetMixin, viewsets.ModelViewSet):
    serializer_class = TestPlanSerializer
    audit_module = '测试计划'
    perm_map = {
        'list': 'project:view', 'retrieve': 'project:view', 'create': 'project:view',
        'update': 'project:view', 'partial_update': 'project:view', 'destroy': 'project:view',
        'run': 'project:view',
    }

    def get_queryset(self):
        qs = scope_queryset(self.request.user, TestPlan.objects.select_related('project', 'suite', 'env', 'created_by'))
        p = self.request.query_params
        if p.get('project'):
            qs = qs.filter(project_id=p.get('project'))
        if p.get('keyword'):
            qs = qs.filter(name__icontains=p.get('keyword'))
        if p.get('status'):
            qs = qs.filter(status=p.get('status'))
        return qs.order_by('-id')

    def _check_refs(self, project, suite, env):
        if suite.project_id != project.id:
            raise BusinessError('套件不属于当前项目')
        if env.project_id != project.id:
            raise BusinessError('测试环境不属于当前项目')

    def create(self, request):
        project = _get_project(request.data.get('project'))
        ensure_project_access(request.user, project.id)
        ensure_writable(project)
        name = str(request.data.get('name', '')).strip()
        if not name:
            raise BusinessError('计划名称不能为空')
        suite = TestSuite.objects.filter(id=request.data.get('suite')).first()
        env = Environment.objects.filter(id=request.data.get('env')).first()
        if not suite:
            raise BusinessError('请选择测试套件')
        if not env:
            raise BusinessError('请选择测试环境')
        self._check_refs(project, suite, env)
        serializer = TestPlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = serializer.save(project=project, created_by=request.user)
        log_operation(request, self.audit_module, '新增测试计划', f'{project.code}:{plan.name}')
        return Response(TestPlanSerializer(plan).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        plan = self.get_object()
        ensure_writable(plan.project)
        serializer = TestPlanSerializer(plan, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        suite = serializer.validated_data.get('suite', plan.suite)
        env = serializer.validated_data.get('env', plan.env)
        self._check_refs(plan.project, suite, env)
        plan = serializer.save()
        log_operation(request, self.audit_module, '修改测试计划', f'{plan.project.code}:{plan.name}')
        return Response(TestPlanSerializer(plan).data)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        plan = self.get_object()
        ensure_writable(plan.project)
        desc = f'{plan.project.code}:{plan.name}'
        plan.delete()
        log_operation(request, self.audit_module, '删除测试计划', desc)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='run')
    def run(self, request, pk=None):
        plan = self.get_object()
        from apps.tasks.services import submit_plan
        task = submit_plan(plan, request.user, 'manual')
        log_operation(request, self.audit_module, '立即执行计划', plan.name, f'任务 #{task.id}')
        return Response({'task_id': task.id, 'task_name': task.name, 'status': task.status},
                        status=status.HTTP_201_CREATED)
