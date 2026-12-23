import { http } from './request'
import type { OptionItem, PageQuery, PageResult, RoleItem } from './types'

export interface RoleQuery extends PageQuery {
  name?: string
  code?: string
  status?: number | ''
}

export interface RolePayload {
  name?: string
  code?: string
  sort?: number
  status?: number
  remark?: string | null
}

export function listRoles(params: RoleQuery): Promise<PageResult<RoleItem>> {
  return http.get<PageResult<RoleItem>>('/roles', { params })
}

export function getRole(id: number): Promise<RoleItem> {
  return http.get<RoleItem>(`/roles/${id}`)
}

export function createRole(data: RolePayload): Promise<RoleItem> {
  return http.post<RoleItem>('/roles', data)
}

export function updateRole(id: number, data: RolePayload): Promise<RoleItem> {
  return http.put<RoleItem>(`/roles/${id}`, data)
}

export function deleteRole(id: number): Promise<null> {
  return http.delete<null>(`/roles/${id}`)
}

export function getRoleMenus(id: number): Promise<number[]> {
  return http.get<number[]>(`/roles/${id}/menus`)
}

export function setRoleMenus(id: number, menuIds: number[]): Promise<null> {
  return http.put<null>(`/roles/${id}/menus`, { menu_ids: menuIds })
}

export function roleOptions(): Promise<OptionItem[]> {
  return http.get<OptionItem[]>('/roles/options')
}
