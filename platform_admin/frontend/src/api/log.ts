import { http } from './request'
import type {
  LoginLogItem,
  OnlineUserItem,
  OperationLogItem,
  PageQuery,
  PageResult,
} from './types'

export interface OperationLogQuery extends PageQuery {
  username?: string
  module?: string
  status?: number | ''
  start_time?: string
  end_time?: string
}

export interface LoginLogQuery extends PageQuery {
  username?: string
  status?: number | ''
  start_time?: string
  end_time?: string
}

export function listOperationLogs(
  params: OperationLogQuery,
): Promise<PageResult<OperationLogItem>> {
  return http.get<PageResult<OperationLogItem>>('/logs/operations', { params })
}

export function getOperationLog(id: number): Promise<OperationLogItem> {
  return http.get<OperationLogItem>(`/logs/operations/${id}`)
}

export function deleteOperationLogs(ids?: number[], all = false): Promise<{ deleted: number }> {
  return http.delete<{ deleted: number }>('/logs/operations', { data: { ids, all } })
}

export function listLoginLogs(params: LoginLogQuery): Promise<PageResult<LoginLogItem>> {
  return http.get<PageResult<LoginLogItem>>('/logs/logins', { params })
}

export function deleteLoginLogs(ids?: number[], all = false): Promise<{ deleted: number }> {
  return http.delete<{ deleted: number }>('/logs/logins', { data: { ids, all } })
}

export function listOnlineUsers(
  params: PageQuery & { username?: string },
): Promise<PageResult<OnlineUserItem>> {
  return http.get<PageResult<OnlineUserItem>>('/logs/online', { params })
}

export function forceLogout(sid: string): Promise<null> {
  return http.delete<null>(`/logs/online/${sid}`)
}
