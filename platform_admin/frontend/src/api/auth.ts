import { http } from './request'
import type { MeInfo, RouteItem, TokenResult } from './types'

export interface LoginPayload {
  username: string
  password: string
}

export function login(data: LoginPayload): Promise<TokenResult> {
  return http.post<TokenResult>('/auth/login', data, { skipAuth: true })
}

export function handoff(token: string): Promise<TokenResult> {
  return http.post<TokenResult>('/auth/handoff', { token }, { skipAuth: true })
}

export function refresh(refreshToken: string): Promise<TokenResult> {
  return http.post<TokenResult>('/auth/refresh', { refresh_token: refreshToken }, { skipAuth: true })
}

export function logout(): Promise<null> {
  return http.post<null>('/auth/logout')
}

export function getMe(): Promise<MeInfo> {
  return http.get<MeInfo>('/auth/me')
}

export function getMyRoutes(): Promise<RouteItem[]> {
  return http.get<RouteItem[]>('/auth/routes')
}

export function changePassword(data: { old_password: string; new_password: string }): Promise<null> {
  return http.put<null>('/auth/password', data)
}

export function updateProfile(data: {
  nickname?: string
  email?: string | null
  phone?: string | null
  gender?: number
  avatar?: string | null
}): Promise<MeInfo> {
  return http.put<MeInfo>('/auth/profile', data)
}
