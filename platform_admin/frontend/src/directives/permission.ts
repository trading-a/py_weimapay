import type { Directive } from 'vue'
import { useAuthStore } from '@/stores/auth'

const permission: Directive<HTMLElement, string | string[]> = {
  mounted(el, binding) {
    const auth = useAuthStore()
    if (!binding.value) return
    if (!auth.hasPerm(binding.value)) {
      el.parentNode?.removeChild(el)
    }
  },
}

export default permission
