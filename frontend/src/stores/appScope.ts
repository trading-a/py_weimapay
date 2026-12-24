import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import http from '../api/http'
import { useAuthStore } from './auth'

export interface AppOption {
  public_id: string
  name: string
  status: string
}

const STORAGE_KEY = 'wm.console.app-scope.v1'

export const useAppScopeStore = defineStore('appScope', () => {
  const auth = useAuthStore()
  const apps = ref<AppOption[]>([])
  const selectedPublicId = ref<string | null>(null)
  const loadedFor = ref<number | null>(null)
  const loading = ref(false)
  const ready = ref(false)
  let pending: Promise<void> | null = null

  const selectedApp = computed(
    () => apps.value.find((app) => app.public_id === selectedPublicId.value) || null,
  )
  const scopeLabel = computed(() => selectedApp.value?.name || '全部应用')
  const scopeParams = computed<Record<string, string>>(() => {
    const params: Record<string, string> = {}
    if (selectedPublicId.value) params.app_public_id = selectedPublicId.value
    return params
  })

  function urlApp(): string | null {
    return new URLSearchParams(window.location.search).get('app')
  }

  function writeUrl(publicId: string | null) {
    const url = new URL(window.location.href)
    if (publicId) url.searchParams.set('app', publicId)
    else url.searchParams.delete('app')
    window.history.replaceState(window.history.state, '', url.toString())
  }

  function storedApp(merchantId: number): string | null {
    try {
      const value = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || 'null')
      if (value?.merchant_id === merchantId && typeof value.public_id === 'string') {
        return value.public_id
      }
    } catch {
      /* storage is only a convenience */
    }
    return null
  }

  function persist(publicId: string | null) {
    const merchantId = auth.merchant?.id
    if (!merchantId) return
    try {
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ merchant_id: merchantId, public_id: publicId }),
      )
    } catch {
      /* selection still works for the current page */
    }
  }

  function select(publicId: string | null) {
    const next = publicId && apps.value.some((app) => app.public_id === publicId)
      ? publicId
      : null
    selectedPublicId.value = next
    persist(next)
    writeUrl(next)
  }

  function clear() {
    select(null)
  }

  function reset() {
    selectedPublicId.value = null
    loadedFor.value = null
    ready.value = false
    apps.value = []
    try {
      window.localStorage.removeItem(STORAGE_KEY)
    } catch {
      /* no-op */
    }
    const url = new URL(window.location.href)
    url.searchParams.delete('app')
    window.history.replaceState(window.history.state, '', url.toString())
  }

  async function ensureLoaded() {
    const merchantId = auth.merchant?.id ?? null
    if (!merchantId) {
      apps.value = []
      selectedPublicId.value = null
      loadedFor.value = null
      ready.value = true
      return
    }
    if (loadedFor.value === merchantId && ready.value) {
      if (urlApp() !== selectedPublicId.value) writeUrl(selectedPublicId.value)
      return
    }
    if (pending && loadedFor.value === merchantId) return pending
    const loadingFor = merchantId
    loadedFor.value = merchantId
    ready.value = false
    pending = (async () => {
      try {
        const res = (await http.get('/console/app-options')) as unknown as { items: AppOption[] }
        if (auth.merchant?.id !== loadingFor) return
        apps.value = res.items || []
        const candidate = urlApp() || storedApp(loadingFor)
        selectedPublicId.value = apps.value.some((app) => app.public_id === candidate)
          ? candidate
          : null
        persist(selectedPublicId.value)
        if (urlApp() !== selectedPublicId.value) writeUrl(selectedPublicId.value)
      } catch {
        if (auth.merchant?.id !== loadingFor) return
        apps.value = []
        selectedPublicId.value = null
        persist(null)
        writeUrl(null)
      } finally {
        if (auth.merchant?.id === loadingFor) {
          ready.value = true
          pending = null
        }
      }
    })()
    return pending
  }

  return {
    apps,
    selectedPublicId,
    selectedApp,
    scopeLabel,
    scopeParams,
    loading,
    ready,
    ensureLoaded,
    select,
    clear,
    reset,
  }
})
