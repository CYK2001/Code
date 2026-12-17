import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { store, loadMe, hasPerm, clearSession } from './store'

import Login from './views/Login.vue'
import Layout from './layout/Layout.vue'
import Dashboard from './views/Dashboard.vue'
import Users from './views/system/Users.vue'
import Roles from './views/system/Roles.vue'
import Logs from './views/system/Logs.vue'
import EmailSettings from './views/system/EmailSettings.vue'
import Projects from './views/Projects.vue'
import ProjectDetail from './views/ProjectDetail.vue'
import ReportDetail from './views/ReportDetail.vue'
import Profile from './views/Profile.vue'

const routes = [
  { path: '/login', component: Login, meta: { public: true, title: '登录' } },
  {
    path: '/', component: Layout, redirect: '/dashboard',
    children: [
      { path: 'dashboard', component: Dashboard, meta: { title: '工作台', perm: 'dashboard:view' } },
      { path: 'system/users', component: Users, meta: { title: '用户管理', perm: 'system:user:view' } },
      { path: 'system/roles', component: Roles, meta: { title: '角色与权限', perm: 'system:role:view' } },
      { path: 'system/logs', component: Logs, meta: { title: '系统日志', perm: 'system:log:view' } },
      { path: 'system/email', component: EmailSettings, meta: { title: '邮件设置', perm: 'system:email:view' } },
      { path: 'projects', component: Projects, meta: { title: '项目列表', perm: 'project:view' } },
      { path: 'projects/:id', component: ProjectDetail, props: true, meta: { title: '项目详情', perm: 'project:view' } },
      { path: 'reports/:id', component: ReportDetail, props: true, meta: { title: '报告详情', perm: 'report:view' } },
      { path: 'profile', component: Profile, meta: { title: '个人中心' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  document.title = (to.meta.title ? to.meta.title + ' - ' : '') + '自动化测试平台'
  if (to.meta.public) return true
  if (!localStorage.getItem('token')) {
    return { path: '/login', query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : {} }
  }
  if (!store.ready) {
    try { await loadMe() } catch (e) { clearSession(); return '/login' }
  }
  if (to.meta.perm && !hasPerm(to.meta.perm)) {
    ElMessage.warning('无权限访问该页面')
    return '/dashboard'
  }
  return true
})

export default router
