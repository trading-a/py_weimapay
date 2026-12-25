import { defineStore } from 'pinia'
import http, { apiState } from '../api/http'

export interface Merchant {
  id: number
  public_id: string
  name: string
  contact_name: string
  contact_email: string
  contact_phone: string
  remark: string
  status: string
  review_reason: string
  approved_at: string | null
  created_at: string
  role?: string | null
  role_label?: string
}

export interface Me {
  user: {
    id: number
    email: string
    display_name: string
    created_at?: string
    last_login_at?: string | null
  }
  active_scope: { type: 'platform' | 'merchant' | 'patron'; merchant_id: number | null; merchant: Merchant | null }
  memberships: Merchant[]
  permissions: string[]
  csrf_token: string
  created_merchant?: { id: number; name: string; status: string } | null
  platform_admin_entry?: boolean
  features?: {
    allow_merchant_registration: boolean
    allow_app_creation: boolean
  }
}

export const useAuthStore = defineStore('auth', {
  state: () => ({
    me: null as Me | null,
    loaded: false,
  }),
  getters: {
    permissions: (state) => new Set(state.me?.permissions || []),
    merchant: (state) => state.me?.active_scope.merchant || null,
    displayName: (state) => state.me?.user.display_name || '',
    isPatron(): boolean {
      return this.me?.active_scope.type === 'patron'
    },
  },
  actions: {
    apply(me: Me) {
      this.me = me
      this.loaded = true
      apiState.csrfToken = me.csrf_token
    },
    async fetchMe() {
      try {
        const me = (await http.get('/auth/me')) as unknown as Me
        this.apply(me)
        return me
      } catch {
        this.me = null
        this.loaded = true
        apiState.csrfToken = ''
        return null
      }
    },
    async login(email: string, password: string) {
      const me = (await http.post('/auth/login', { email, password })) as unknown as Me
      this.apply(me)
      return me
    },
    async register(payload: { email: string; password: string; display_name: string; merchant_name?: string }) {
      const me = (await http.post('/auth/register', payload)) as unknown as Me
      this.apply(me)
      return me
    },
    async logout() {
      try {
        await http.post('/auth/logout')
      } finally {
        this.me = null
        apiState.csrfToken = ''
      }
    },
    async switchScope(type: string, merchantId?: number) {
      const me = (await http.post('/auth/switch-scope', { type, merchant_id: merchantId })) as unknown as Me
      this.apply(me)
      return me
    },
    can(permission: string) {
      return this.permissions.has(permission)
    },
  },
})
