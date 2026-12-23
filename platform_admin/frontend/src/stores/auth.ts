import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import * as authApi from '@/api/auth'
import type { LoginPayload } from '@/api/auth'
import type { MeInfo } from '@/api/types'
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from '@/utils/auth'

export const useAuthStore = defineStore('auth', () => {
  const accessToken = ref(getAccessToken())
  const refreshToken = ref(getRefreshToken())
  const user = ref<MeInfo | null>(null)
  const permissions = ref<string[]>([])

  const roles = computed(() => user.value?.roles ?? [])
  const isSuperadmin = computed(
    () => Boolean(user.value?.is_superadmin) || permissions.value.includes('*:*:*'),
  )
  const displayName = computed(() => user.value?.nickname || user.value?.username || '')

  async function login(payload: LoginPayload) {
    const data = await authApi.login(payload)
    setTokens(data.access_token, data.refresh_token)
    accessToken.value = data.access_token
    refreshToken.value = data.refresh_token
    return data
  }

  async function handoffLogin(token: string) {
    const data = await authApi.handoff(token)
    setTokens(data.access_token, data.refresh_token)
    accessToken.value = data.access_token
    refreshToken.value = data.refresh_token
    return data
  }

  async function fetchMe() {
    const me = await authApi.getMe()
    user.value = me
    permissions.value = me.permissions || []
    return me
  }

  async function logout() {
    try {
      await authApi.logout()
    } catch {
      // Token may already be invalid; local cleanup is what matters.
    }
    reset()
  }

  function reset() {
    clearTokens()
    accessToken.value = ''
    refreshToken.value = ''
    user.value = null
    permissions.value = []
  }

  function hasPerm(code: string | string[]): boolean {
    if (isSuperadmin.value) return true
    const codes = Array.isArray(code) ? code : [code]
    return codes.some((item) => permissions.value.includes(item))
  }

  return {
    accessToken,
    refreshToken,
    user,
    permissions,
    roles,
    isSuperadmin,
    displayName,
    login,
    handoffLogin,
    fetchMe,
    logout,
    reset,
    hasPerm,
  }
})
