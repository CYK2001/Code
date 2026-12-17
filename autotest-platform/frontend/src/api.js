import axios from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({ baseURL: '/api', timeout: 180000 })

http.interceptors.request.use((cfg) => {
  const token = localStorage.getItem('token')
  if (token) cfg.headers.Authorization = 'Token ' + token
  return cfg
})

http.interceptors.response.use(
  (res) => {
    if (res.config.responseType === 'blob') return res
    const body = res.data
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code === 0) return body.data
      const msg = body.message || `操作失败（错误码 ${body.code}）`
      if (!res.config.silent) ElMessage.error(msg)
      return Promise.reject(new Error(msg))
    }
    return body
  },
  async (err) => {
    const res = err.response
    let msg = err.message || '网络错误'
    if (err.code === 'ECONNABORTED') {
      msg = '请求超时，请稍后重试'
    } else if (!res) {
      msg = '无法连接服务器，请检查后端服务是否已启动'
    }
    if (res) {
      let body = res.data
      if (body instanceof Blob) {
        try { body = JSON.parse(await body.text()) } catch (e) { body = null }
      }
      if (body && body.message) msg = body.message
      if (res.status === 401) {
        localStorage.removeItem('token')
        if (!location.pathname.startsWith('/login')) location.href = '/login'
        return Promise.reject(new Error(msg))
      }
    }
    if (!(err.config && err.config.silent)) ElMessage.error(msg)
    return Promise.reject(new Error(msg))
  }
)

function filenameFromDisposition(cd, fallback) {
  if (!cd) return fallback
  const m = /filename\*=UTF-8''([^;]+)/i.exec(cd) || /filename="?([^";]+)"?/i.exec(cd)
  if (m && m[1]) {
    try { return decodeURIComponent(m[1]) } catch (e) { return m[1] }
  }
  return fallback
}

export const api = {
  get: (url, params, cfg = {}) => http.get(url, { params, ...cfg }),
  post: (url, data, cfg = {}) => http.post(url, data, cfg),
  put: (url, data, cfg = {}) => http.put(url, data, cfg),
  del: (url, cfg = {}) => http.delete(url, cfg),
  upload: (url, formData, cfg = {}) => http.post(url, formData, { headers: { 'Content-Type': 'multipart/form-data' }, ...cfg }),
  download: async (url, params, fallbackName, cfg = {}) => {
    const res = await http.get(url, { params, responseType: 'blob', ...cfg })
    const name = filenameFromDisposition(res.headers['content-disposition'], fallbackName)
    const blob = new Blob([res.data])
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = name
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    setTimeout(() => URL.revokeObjectURL(link.href), 2000)
    return name
  },
}
