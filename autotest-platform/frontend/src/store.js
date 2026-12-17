import { reactive } from 'vue'
import { api } from './api'

export const store = reactive({
  user: null,
  perms: [],
  menus: [],
  dataScope: '',
  ready: false,
})

export function setSession(payload) {
  if (payload.token) localStorage.setItem('token', payload.token)
  store.user = payload.user
  store.perms = payload.permissions || []
  store.menus = payload.menus || []
  store.dataScope = payload.data_scope || ''
  store.ready = true
}

export function clearSession() {
  localStorage.removeItem('token')
  store.user = null
  store.perms = []
  store.menus = []
  store.dataScope = ''
  store.ready = false
}

export function hasPerm(code) {
  if (!code) return true
  return store.perms.includes(code)
}

// 项目内写权限：项目角色为 项目管理员/测试工程师（项目角色只由项目成员表决定，与系统角色无关）
export function isProjWriter(project) {
  return !!project && ['manager', 'tester'].includes(project.my_role) && project.status !== 'archived'
}

// 项目管理权限：本项目唯一的项目管理员（每个项目仅一名，可转交，转交后原管理员变为只读）
export function isProjManager(project) {
  return !!project && project.my_role === 'manager' && project.status !== 'archived'
}

export async function loadMe() {
  const data = await api.get('/auth/me', null, { silent: true })
  store.user = data.user
  store.perms = data.permissions || []
  store.menus = data.menus || []
  store.dataScope = data.data_scope || ''
  store.ready = true
  return data
}

export async function logout() {
  try { await api.post('/auth/logout', {}, { silent: true }) } catch (e) { /* ignore */ }
  clearSession()
}
