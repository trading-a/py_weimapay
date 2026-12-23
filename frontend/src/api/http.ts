import axios from 'axios'

export const apiState = { csrfToken: '' }

const http = axios.create({
  baseURL: '/api',
  withCredentials: true,
  timeout: 15000,
})

http.interceptors.request.use((config) => {
  const method = (config.method || 'get').toUpperCase()
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && apiState.csrfToken) {
    config.headers = config.headers || {}
    config.headers['X-CSRF-Token'] = apiState.csrfToken
  }
  return config
})

http.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const status = error.response?.status
    const message = error.response?.data?.message || error.response?.data?.detail || '网络请求失败，请稍后重试'
    if (status === 401 && !String(error.config?.url || '').includes('/auth/')) {
      apiState.csrfToken = ''
      if (!window.location.pathname.startsWith('/login')) {
        const redirect = encodeURIComponent(window.location.pathname + window.location.search)
        window.location.assign(`/login?redirect=${redirect}`)
      }
    }
    return Promise.reject(new Error(message))
  },
)

export default http

