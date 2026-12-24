import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { http } from '@/api/request'

export interface MerchantOption {
  id: number
  name: string
  status: string
}

export interface AppOption {
  public_id: string
  name: string
  status: string
  merchant_id: number
}

export function useBusinessScope(load: () => Promise<void> | void) {
  const route = useRoute()
  const router = useRouter()
  const merchants = ref<MerchantOption[]>([])
  const apps = ref<AppOption[]>([])
  const merchantId = ref<number | undefined>(undefined)
  const appPublicId = ref<string | undefined>(undefined)
  const loading = ref(false)
  const ready = ref(false)

  const scopeParams = computed(() => ({
    merchant_id: merchantId.value || undefined,
    app_public_id: appPublicId.value || undefined,
  }))
  const hasScope = computed(() => Boolean(merchantId.value || appPublicId.value))

  async function loadMerchants() {
    const result: MerchantOption[] = []
    let page = 1
    while (true) {
      const res = await http.get<any>('/payment-admin/merchants', {
        params: { page, page_size: 100 },
      })
      result.push(...(res.items || []))
      if (!res.items?.length || result.length >= Number(res.total || 0) || page >= 100) break
      page += 1
    }
    merchants.value = result
  }

  async function loadApps(merchant?: number) {
    if (!merchant) {
      apps.value = []
      return
    }
    apps.value = await http.get<any>('/payment-admin/app-options', {
      params: { merchant_id: merchant },
    }) || []
  }

  function queryMerchant() {
    const value = Number(route.query.merchant_id)
    return Number.isInteger(value) && value > 0 ? value : undefined
  }

  function queryApp() {
    const value = route.query.app
    return typeof value === 'string' && value ? value : undefined
  }

  async function syncQuery() {
    await router.replace({
      query: {
        ...route.query,
        merchant_id: merchantId.value ? String(merchantId.value) : undefined,
        app: appPublicId.value || undefined,
      },
    })
  }

  async function reload() {
    await load()
  }

  async function changeMerchant(value: number | '' | undefined) {
    merchantId.value = value === '' || value == null ? undefined : Number(value)
    appPublicId.value = undefined
    await loadApps(merchantId.value)
    await syncQuery()
    await reload()
  }

  async function changeApp(value: string | undefined) {
    appPublicId.value = value || undefined
    await syncQuery()
    await reload()
  }

  async function clearScope() {
    merchantId.value = undefined
    appPublicId.value = undefined
    apps.value = []
    await syncQuery()
    await reload()
  }

  onMounted(async () => {
    loading.value = true
    try {
      await loadMerchants()
      const wantedMerchant = queryMerchant()
      if (wantedMerchant && merchants.value.some((item) => item.id === wantedMerchant)) {
        merchantId.value = wantedMerchant
      }
      if (merchantId.value) {
        await loadApps(merchantId.value)
        const wantedApp = queryApp()
        if (wantedApp && apps.value.some((item) => item.public_id === wantedApp)) {
          appPublicId.value = wantedApp
        }
      }
      await syncQuery()
      ready.value = true
      await reload()
    } finally {
      loading.value = false
    }
  })

  return {
    merchants,
    apps,
    merchantId,
    appPublicId,
    loading,
    ready,
    scopeParams,
    hasScope,
    changeMerchant,
    changeApp,
    clearScope,
  }
}
