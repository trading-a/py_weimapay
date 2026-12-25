export interface ApiResponse<T = unknown> {
  code: number
  message: string
  data: T
}

export interface PageResult<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface PageQuery {
  page?: number
  page_size?: number
}

export interface ConfigItem {
  id: number
  name: string
  config_key: string
  config_value: string | null
  config_group: string
  value_type: string
  is_builtin: boolean
  remark: string | null
  created_at: string | null
  updated_at: string | null
}

export interface UserBrief {
  id: number
  username: string
  nickname: string
  is_superadmin: boolean
}

export interface RoleBrief {
  id: number
  name: string
  code: string
}

export interface MeInfo {
  id: number
  username: string
  nickname: string
  email: string | null
  phone: string | null
  gender: number
  avatar: string | null
  is_superadmin: boolean
  roles: RoleBrief[]
  permissions: string[]
}

export interface TokenResult {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  user: UserBrief | null
}

export interface UserItem {
  id: number
  username: string
  nickname: string
  email: string | null
  phone: string | null
  gender: number
  avatar: string | null
  status: number
  is_superadmin: boolean
  remark: string | null
  last_login_at: string | null
  last_login_ip: string | null
  created_at: string | null
  role_ids: number[]
  role_names: string[]
}

export interface RoleItem {
  id: number
  name: string
  code: string
  sort: number
  status: number
  is_builtin: boolean
  remark: string | null
  created_at: string | null
  user_count: number
}

export interface MenuItem {
  id: number
  parent_id: number | null
  name: string
  type: 'M' | 'C' | 'F'
  path: string | null
  component: string | null
  redirect: string | null
  icon: string | null
  permission: string | null
  sort: number
  visible: boolean
  status: number
  keep_alive: boolean
  is_builtin?: boolean
  children?: MenuItem[]
}

export interface RouteItem {
  id: number
  parent_id: number | null
  name: string
  path: string | null
  component: string | null
  redirect: string | null
  icon: string | null
  visible: boolean
  keep_alive: boolean
  sort: number
  children?: RouteItem[]
}

export interface OperationLogItem {
  id: number
  user_id: number | null
  username: string | null
  sid: string | null
  module: string
  action: string
  method: string
  path: string
  perm_code: string | null
  ip: string | null
  user_agent: string | null
  request_params: string | null
  status: number
  error_msg: string | null
  duration_ms: number
  created_at: string | null
}

export interface LoginLogItem {
  id: number
  user_id: number | null
  username: string
  ip: string | null
  user_agent: string | null
  status: number
  message: string | null
  login_at: string | null
}

export interface OnlineUserItem {
  sid: string
  user_id: number
  username: string
  nickname: string
  ip: string | null
  user_agent: string | null
  login_at: string | null
  last_active_at: string | null
  expires_at: string | null
}

export interface OptionItem {
  id: number
  name: string
  code?: string
}
