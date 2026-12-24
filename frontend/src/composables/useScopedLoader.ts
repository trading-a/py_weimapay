import { onMounted, watch } from 'vue'
import { useAppScopeStore } from '../stores/appScope'

/** Load the shared app scope first, then reload the page whenever it changes. */
export function useScopedLoader(load: () => Promise<void> | void) {
  const scope = useAppScopeStore()
  let initialized = false

  onMounted(async () => {
    await scope.ensureLoaded()
    initialized = true
    await load()
  })

  watch(
    () => scope.selectedPublicId,
    async () => {
      if (initialized) await load()
    },
  )

  return scope
}
