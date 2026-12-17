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
