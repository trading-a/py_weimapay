import axios, {
  type AxiosError,
  type AxiosRequestConfig,
  type InternalAxiosRequestConfig,
} from 'axios'
import { ElMessage } from 'element-plus'
import type { ApiResponse } from './types'
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from '@/utils/auth'

const baseURL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

declare module 'axios' {
  export interface AxiosRequestConfig {
    skipAuth?: boolean
    _retry?: boolean
  }
}

const client = axios.create({
  baseURL,
  timeout: 15000,
})

client.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (!config.skipAuth) {
    const token = getAccessToken()
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
  }
  return config
})

let refreshPromise: Promise<string | null> | null = null

async function refreshAccessToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise
  refreshPromise = (async () => {
    const refreshToken = getRefreshToken()
    if (!refreshToken) return null
    try {
      const response = await axios.post<ApiResponse<{ access_token: string; refresh_token: string }>>(
        `${baseURL}/auth/refresh`,
        { refresh_token: refreshToken },
        { timeout: 15000 },
      )
      if (response.data?.code === 0 && response.data.data?.access_token) {
        setTokens(response.data.data.access_token, response.data.data.refresh_token)
        return response.data.data.access_token
      }
      return null
    } catch {
      return null
    }
  })().finally(() => {
    refreshPromise = null
  })
  return refreshPromise
}

client.interceptors.response.use(
  (response) => {
    const body = response.data
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code === 0) return body.data
      ElMessage.error(body.message || '请求失败')
      return Promise.reject(new Error(body.message || '请求失败'))
    }
    return body
  },
  async (error: AxiosError<ApiResponse>) => {
    const status = error.response?.status
    const config = error.config
    const url = String(config?.url || '')

    if (
      status === 401 &&
      config &&
      !config._retry &&
      !config.skipAuth &&
      !url.includes('/auth/login') &&
      !url.includes('/auth/refresh')
    ) {
      const token = await refreshAccessToken()
      if (token) {
        config._retry = true
        return client.request(config)
      }
      clearTokens()
      if (!window.location.pathname.startsWith('/login')) {
        const redirect = encodeURIComponent(window.location.pathname + window.location.search)
        window.location.href = `/login?redirect=${redirect}`
      }
      return Promise.reject(error)
    }

    if (status !== 401 || config?.skipAuth) {
      const message =
        error.response?.data?.message ||
        (status === 403 ? '没有操作权限' : '网络请求失败，请稍后重试')
      ElMessage.error(message)
    }
    return Promise.reject(error)
  },
)

export const http = {
  get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
    return client.get(url, config) as unknown as Promise<T>
  },
  post<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
    return client.post(url, data, config) as unknown as Promise<T>
  },
  put<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
    return client.put(url, data, config) as unknown as Promise<T>
  },
  patch<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
    return client.patch(url, data, config) as unknown as Promise<T>
  },
  delete<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
    return client.delete(url, config) as unknown as Promise<T>
  },
}

export default client
