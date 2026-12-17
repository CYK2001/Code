"""权限点与内置角色的统一定义（初始化脚本与菜单接口共用）。

字段：code, name, type(menu/action), parent_code, route, icon, sort
"""

PERMISSIONS = [
    # ---- 菜单 ----
    ('dashboard:view', '工作台', 'menu', None, '/dashboard', 'Odometer', 1),

    ('project', '项目管理', 'menu', None, '', 'Folder', 20),
    ('project:list', '项目列表', 'menu', 'project', '/projects', '', 21),

    ('task:list', '任务', 'node', None, '', '', 30),
    ('report:list', '报告', 'node', None, '', '', 40),

    ('system', '系统管理', 'menu', None, '', 'Setting', 50),
    ('system:user', '用户管理', 'menu', 'system', '/system/users', '', 51),
    ('system:role', '角色与权限', 'menu', 'system', '/system/roles', '', 52),
    ('system:log', '系统日志', 'menu', 'system', '/system/logs', '', 53),
    ('system:email', '邮件设置', 'menu', 'system', '/system/email', '', 54),

    # ---- 用户管理 ----
    ('system:user:view', '查看用户', 'action', 'system:user', '', '', 0),
    ('system:user:create', '新增用户', 'action', 'system:user', '', '', 0),
    ('system:user:edit', '编辑/启停用户', 'action', 'system:user', '', '', 0),
    ('system:user:reset', '重置密码', 'action', 'system:user', '', '', 0),
    ('system:user:delete', '删除用户', 'action', 'system:user', '', '', 0),
    ('system:user:import', '批量导入用户', 'action', 'system:user', '', '', 0),

    # ---- 角色管理 ----
    ('system:role:view', '查看角色', 'action', 'system:role', '', '', 0),
    ('system:role:edit', '编辑角色', 'action', 'system:role', '', '', 0),
    ('system:role:grant', '角色授权', 'action', 'system:role', '', '', 0),

    # ---- 系统日志 ----
    ('system:log:view', '查看日志', 'action', 'system:log', '', '', 0),

    # ---- 邮件设置 ----
    ('system:email:view', '查看邮件设置', 'action', 'system:email', '', '', 0),
    ('system:email:edit', '编辑邮件设置', 'action', 'system:email', '', '', 0),

    # ---- 项目 ----
    ('project:view', '查看项目', 'action', 'project:list', '', '', 0),
    ('project:create', '创建项目', 'action', 'project:list', '', '', 0),
    ('project:edit', '编辑/归档项目', 'action', 'project:list', '', '', 0),
    ('project:delete', '删除项目', 'action', 'project:list', '', '', 0),
    ('project:member', '项目成员维护', 'action', 'project:list', '', '', 0),
    ('project:env', '测试环境维护', 'action', 'project:list', '', '', 0),

    # ---- POM 页面对象 ----
    ('pom:view', '查看页面对象', 'action', 'project:list', '', '', 0),
    ('pom:edit', '编辑页面对象', 'action', 'project:list', '', '', 0),
    ('pom:version', '页面对象版本管理', 'action', 'project:list', '', '', 0),
    ('pom:probe', '元素在线探测', 'action', 'project:list', '', '', 0),
    ('pom:export', 'POM 代码导出', 'action', 'project:list', '', '', 0),

    # ---- 用例 ----
    ('case:view', '查看用例', 'action', 'project:list', '', '', 0),
    ('case:edit', '编辑用例', 'action', 'project:list', '', '', 0),
    ('case:run', '用例调试运行', 'action', 'project:list', '', '', 0),
    ('case:import', '用例导入导出', 'action', 'project:list', '', '', 0),

    # ---- 套件 ----
    ('suite:view', '查看套件', 'action', 'project:list', '', '', 0),
    ('suite:edit', '编辑套件', 'action', 'project:list', '', '', 0),

    # ---- 计划 ----
    ('plan:view', '查看测试计划', 'action', 'project:list', '', '', 0),
    ('plan:edit', '编辑测试计划', 'action', 'project:list', '', '', 0),
    ('plan:run', '立即执行计划', 'action', 'project:list', '', '', 0),

    # ---- 任务 ----
    ('task:view', '查看任务', 'action', 'task:list', '', '', 0),
    ('task:cancel', '取消任务', 'action', 'task:list', '', '', 0),

    # ---- 报告 ----
    ('report:view', '查看报告', 'action', 'report:list', '', '', 0),
    ('report:export', '导出报告', 'action', 'report:list', '', '', 0),
    ('report:share', '分享报告', 'action', 'report:list', '', '', 0),
    ('report:compare', '报告历史对比', 'action', 'report:list', '', '', 0),
    ('report:archive', '归档报告', 'action', 'report:list', '', '', 0),
]

ALL_CODES = [p[0] for p in PERMISSIONS]

ROLE_DEFS = {
    'admin': {
        'name': '系统管理员',
        'description': '拥有全部权限，可管理用户、角色与全部项目数据',
        'data_scope': 'ALL',
        'codes': ALL_CODES,
    },
    'pm': {
        'name': '项目管理员',
        'description': '管理所参与项目的全部测试资产、成员、环境、任务与报告',
        'data_scope': 'PROJECT',
        'codes': [
            'dashboard:view', 'project', 'project:list', 'project:view', 'project:create',
            'project:edit', 'project:delete', 'project:member', 'project:env',
            'task:list', 'report:list',
            'pom:view', 'pom:edit', 'pom:version', 'pom:probe', 'pom:export',
            'case:view', 'case:edit', 'case:run', 'case:import',
            'suite:view', 'suite:edit', 'plan:view', 'plan:edit', 'plan:run',
            'task:view', 'task:cancel',
            'report:view', 'report:export', 'report:share', 'report:compare', 'report:archive',
        ],
    },
    'tester': {
        'name': '测试工程师',
        'description': '维护页面对象、用例、套件与计划，执行任务并查看报告',
        'data_scope': 'PROJECT',
        'codes': [
            'dashboard:view', 'project', 'project:list', 'project:view',
            'task:list', 'report:list',
            'pom:view', 'pom:edit', 'pom:version', 'pom:probe', 'pom:export',
            'case:view', 'case:edit', 'case:run', 'case:import',
            'suite:view', 'suite:edit', 'plan:view', 'plan:edit', 'plan:run',
            'task:view', 'task:cancel',
            'report:view', 'report:export', 'report:compare',
        ],
    },
    'guest': {
        'name': '只读访客',
        'description': '仅可查看所参与项目的用例、计划、任务与报告',
        'data_scope': 'PROJECT',
        'codes': [
            'dashboard:view', 'project', 'project:list', 'project:view',
            'task:list', 'report:list',
            'pom:view', 'case:view', 'suite:view', 'plan:view', 'task:view', 'report:view',
        ],
    },
}
