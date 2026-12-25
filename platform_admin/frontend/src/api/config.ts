import { http } from './request'
import type { ConfigItem, PageQuery, PageResult } from './types'

export interface ConfigQuery extends PageQuery {
  keyword?: string
  config_group?: string
}

export interface ConfigPayload {
  name?: string
  config_key?: string
  config_value?: string | null
  config_group?: string
  value_type?: string
  remark?: string | null
}

export function listConfigs(params: ConfigQuery): Promise<PageResult<ConfigItem>> {
  return http.get<PageResult<ConfigItem>>('/system-configs', { params })
}

export function getConfig(id: number): Promise<ConfigItem> {
  return http.get<ConfigItem>(`/system-configs/${id}`)
}

export function createConfig(data: ConfigPayload): Promise<ConfigItem> {
  return http.post<ConfigItem>('/system-configs', data)
}

export function updateConfig(id: number, data: ConfigPayload): Promise<ConfigItem> {
  return http.put<ConfigItem>(`/system-configs/${id}`, data)
}

export function deleteConfig(id: number): Promise<null> {
  return http.delete<null>(`/system-configs/${id}`)
}
