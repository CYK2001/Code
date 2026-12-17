import os

from django.conf import settings
from django.conf.urls.static import static
from django.http import HttpResponse, JsonResponse
from django.urls import include, path, re_path
from django.views.static import serve
from rest_framework.routers import DefaultRouter

from apps.accounts.views import (CaptchaView, ChangePasswordView, DashboardView, EmailSettingView,
                                 LoginLogView, LoginView, LogoutView, MeView, OperationLogView,
                                 PermissionTreeView, ProfileView, RoleViewSet, UserViewSet)
from apps.projects.views import (PomPageViewSet, ProjectViewSet, TestCaseViewSet,
                                 TestPlanViewSet, TestSuiteViewSet)
from apps.reports.views import ReportViewSet, share_report_download, share_report_page
from apps.tasks.views import TaskViewSet

router = DefaultRouter()
router.register('users', UserViewSet, basename='user')
router.register('roles', RoleViewSet, basename='role')
router.register('projects', ProjectViewSet, basename='project')
router.register('pages', PomPageViewSet, basename='page')
router.register('cases', TestCaseViewSet, basename='case')
router.register('suites', TestSuiteViewSet, basename='suite')
router.register('plans', TestPlanViewSet, basename='plan')
router.register('tasks', TaskViewSet, basename='task')
router.register('reports', ReportViewSet, basename='report')


def healthz(request):
    return JsonResponse({'status': 'ok', 'time': __import__('time').strftime('%Y-%m-%d %H:%M:%S')})


def api_not_found(request):
    return JsonResponse({'code': 404, 'message': '接口不存在', 'data': None}, status=404)


def spa_index(request):
    """Vue 单页应用入口：非 /api、非静态资源的未匹配路径统一回退到 index.html。"""
    index_path = os.path.join(settings.BASE_DIR, 'static', 'frontend', 'index.html')
    if os.path.exists(index_path):
        with open(index_path, 'rb') as f:
            resp = HttpResponse(f.read(), content_type='text/html; charset=utf-8')
            # index.html 引用带 hash 的静态资源；本体禁止缓存，避免前端更新后浏览器仍用旧版
            resp['Cache-Control'] = 'no-cache'
            return resp
    return HttpResponse(
        '前端尚未构建：请在 frontend 目录执行 npm install && npm run build，构建产物输出到 backend/static/frontend。',
        content_type='text/plain; charset=utf-8')


urlpatterns = [
    path('healthz', healthz),

    # 认证与个人中心
    path('api/auth/captcha', CaptchaView.as_view()),
    path('api/auth/login', LoginView.as_view()),
    path('api/auth/logout', LogoutView.as_view()),
    path('api/auth/me', MeView.as_view()),
    path('api/auth/profile', ProfileView.as_view()),
    path('api/auth/change-password', ChangePasswordView.as_view()),

    path('api/permissions/tree', PermissionTreeView.as_view()),
    path('api/logs/login-logs', LoginLogView.as_view()),
    path('api/logs/operation-logs', OperationLogView.as_view()),
    path('api/system/email-settings', EmailSettingView.as_view()),
    path('api/dashboard', DashboardView.as_view()),

    path('api/', include(router.urls)),
    re_path(r'^api/.*$', api_not_found),

    # 演示被测系统（供页面对象探测与执行引擎联调使用）
    path('demo/<path:path>', serve, {'document_root': os.path.join(settings.BASE_DIR, 'static', 'demo')}),

    # 报告公网分享页（无需登录）
    path('share/report/<str:token>/download', share_report_download),
    path('share/report/<str:token>', share_report_page),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

urlpatterns += [
    re_path(r'^.*$', spa_index),
]
