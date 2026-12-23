import { http } from './request'
import type { PageQuery, PageResult, UserItem } from './types'

export interface UserQuery extends PageQuery {
  username?: string
  nickname?: string
  phone?: string
  status?: number | ''
}

export interface UserPayload {
  username?: string
  password?: string
  nickname?: string
  email?: string | null
  phone?: string | null
  gender?: number
  status?: number
  remark?: string | null
  role_ids?: number[]
}

export function listUsers(params: UserQuery): Promise<PageResult<UserItem>> {
  return http.get<PageResult<UserItem>>('/users', { params })
}

export function getUser(id: number): Promise<UserItem> {
  return http.get<UserItem>(`/users/${id}`)
}

export function createUser(data: UserPayload): Promise<UserItem> {
  return http.post<UserItem>('/users', data)
}

export function updateUser(id: number, data: UserPayload): Promise<UserItem> {
  return http.put<UserItem>(`/users/${id}`, data)
}

export function deleteUser(id: number): Promise<null> {
  return http.delete<null>(`/users/${id}`)
}

export function setUserStatus(id: number, status: number): Promise<UserItem> {
  return http.put<UserItem>(`/users/${id}/status`, { status })
}

export function resetUserPassword(id: number, password: string): Promise<null> {
  return http.put<null>(`/users/${id}/password`, { password })
}

export function setUserRoles(id: number, roleIds: number[]): Promise<UserItem> {
  return http.put<UserItem>(`/users/${id}/roles`, { role_ids: roleIds })
}
