import { http } from './request'
import type { MenuItem } from './types'

export interface MenuPayload {
  parent_id?: number | null
  name?: string
  type?: 'M' | 'C' | 'F'
  path?: string | null
  component?: string | null
  redirect?: string | null
  icon?: string | null
  permission?: string | null
  sort?: number
  visible?: boolean
  status?: number
  keep_alive?: boolean
}

export function getMenuTree(includeButtons = true): Promise<MenuItem[]> {
  return http.get<MenuItem[]>('/menus/tree', { params: { include_buttons: includeButtons } })
}

export function getMenu(id: number): Promise<MenuItem> {
  return http.get<MenuItem>(`/menus/${id}`)
}

export function createMenu(data: MenuPayload): Promise<MenuItem> {
  return http.post<MenuItem>('/menus', data)
}

export function updateMenu(id: number, data: MenuPayload): Promise<MenuItem> {
  return http.put<MenuItem>(`/menus/${id}`, data)
}

export function deleteMenu(id: number): Promise<null> {
  return http.delete<null>(`/menus/${id}`)
}
