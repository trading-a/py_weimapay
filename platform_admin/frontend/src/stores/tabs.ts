import { ref } from 'vue'
import { defineStore } from 'pinia'
import type { RouteLocationNormalized } from 'vue-router'

export interface TabItem {
  path: string
  title: string
  affix?: boolean
}

export const useTabsStore = defineStore('tabs', () => {
  const visited = ref<TabItem[]>([])

  function add(route: RouteLocationNormalized) {
    if (route.meta.hidden || !route.meta.title) return
    if (visited.value.some((item) => item.path === route.path)) return
    visited.value.push({
      path: route.path,
      title: String(route.meta.title),
      affix: route.path === '/dashboard',
    })
  }

  function remove(path: string): string {
    const index = visited.value.findIndex((item) => item.path === path)
    visited.value = visited.value.filter((item) => item.path !== path)
    if (visited.value.length === 0) return '/'
    const next = visited.value[Math.min(index, visited.value.length - 1)]
    return next.path
  }

  function closeOthers(path: string) {
    visited.value = visited.value.filter((item) => item.path === path || item.affix)
  }

  function reset() {
    visited.value = []
  }

  return { visited, add, remove, closeOthers, reset }
})
