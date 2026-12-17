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
