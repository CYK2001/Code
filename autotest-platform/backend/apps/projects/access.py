"""项目数据范围控制：管理员(ALL)可访问全部项目，其余用户仅可访问参与的项目。"""
from apps.common.exceptions import BusinessError
from apps.projects.models import Project, ProjectMember


def accessible_project_ids(user):
    """返回可访问项目 id 列表；返回 None 表示不受限（全部项目）。"""
    if user.is_superuser or user.get_data_scope() == 'ALL':
        return None
    return list(ProjectMember.objects.filter(user_id=user.id).values_list('project_id', flat=True))


def ensure_project_access(user, project_id):
    pids = accessible_project_ids(user)
    if pids is None:
        if not Project.objects.filter(id=project_id).exists():
            raise BusinessError('项目不存在', status_code=404)
        return
    if int(project_id) not in pids:
        raise BusinessError('无权访问该项目', status_code=403)


def scope_queryset(user, qs, field='project_id'):
    pids = accessible_project_ids(user)
    if pids is None:
        return qs
    return qs.filter(**{f'{field}__in': pids})


# ------------------------------ 项目角色 ------------------------------
# 项目角色等级：guest(1) 只读 < tester(2) 可执行 < manager(3) 管理项目
ROLE_RANK = {'guest': 1, 'tester': 2, 'manager': 3}
ROLE_LABELS = {'manager': '项目管理员', 'tester': '测试工程师', 'guest': '只读访客'}


def project_role_of(user, project):
    """用户在项目上的有效角色：只由项目成员表决定。
    系统角色（超管/ALL 数据范围）与负责人身份不参与项目角色判断——
    系统角色只管菜单/数据范围/平台级操作，项目内操作一律看成员表的项目角色。
    每个项目仅有一名项目管理员（创建人默认；添加成员为 manager 即转交，原管理员降为 guest）。"""
    m = ProjectMember.objects.filter(project_id=project.id, user_id=user.id).first()
    return m.project_role if m else None


def get_manager(project):
    """返回项目当前唯一的管理员成员记录（无则 None）。"""
    return (project.members.filter(project_role='manager')
            .select_related('user').first())


def has_project_role(user, project, min_role):
    role = project_role_of(user, project)
    return bool(role) and ROLE_RANK.get(role, 0) >= ROLE_RANK[min_role]


def require_project_role(user, project, min_role):
    if not has_project_role(user, project, min_role):
        raise BusinessError(f'项目权限不足：该操作需要项目角色「{ROLE_LABELS.get(min_role, min_role)}」', status_code=403)
