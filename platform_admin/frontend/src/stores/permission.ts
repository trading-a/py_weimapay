import { ref } from 'vue'
import { defineStore } from 'pinia'
import type { RouteRecordRaw, Router } from 'vue-router'
import { getMyRoutes } from '@/api/auth'
import type { RouteItem } from '@/api/types'

const viewModules = import.meta.glob('../views/**/*.vue')

function resolveView(component: string | null) {
  if (!component) {
    return () => import('@/views/error/404.vue')
  }
  const key = `../views/${component}.vue`
  return (viewModules[key] as unknown as () => Promise<unknown>) || (() => import('@/views/error/404.vue'))
}

function flatten(nodes: RouteItem[], output: RouteRecordRaw[]): void {
  for (const node of nodes) {
    if (node.children && node.children.length) {
      flatten(node.children, output)
      continue
    }
    if (!node.path || !node.component) continue
    output.push({
      path: node.path,
      name: `Menu_${node.id}`,
      component: resolveView(node.component) as RouteRecordRaw['component'],
      redirect: node.redirect || undefined,
      meta: {
        title: node.name,
        icon: node.icon || undefined,
        hidden: !node.visible,
        keepAlive: node.keep_alive,
      },
    } as RouteRecordRaw)
  }
}

export const usePermissionStore = defineStore('permission', () => {
  const menuTree = ref<RouteItem[]>([])
  const routes = ref<RouteRecordRaw[]>([])
  const addedNames = ref<string[]>([])
  const loaded = ref(false)

  async function generateRoutes() {
    const tree = await getMyRoutes()
    menuTree.value = tree
    const output: RouteRecordRaw[] = []
    flatten(tree, output)
    routes.value = output
    loaded.value = true
    return output
  }

  function addRoutes(router: Router) {
    for (const route of routes.value) {
      router.addRoute('Layout', route)
      if (route.name) addedNames.value.push(String(route.name))
    }
  }

  function removeRoutes(router: Router) {
    for (const name of addedNames.value) {
      if (router.hasRoute(name)) router.removeRoute(name)
    }
    addedNames.value = []
    loaded.value = false
  }

  function reset() {
    menuTree.value = []
    routes.value = []
    addedNames.value = []
    loaded.value = false
  }

  function homePath(): string {
    return routes.value[0]?.path || '/403'
  }

  function trail(path: string): RouteItem[] {
    const walk = (nodes: RouteItem[], prefix: RouteItem[]): RouteItem[] | null => {
      for (const node of nodes) {
        const next = [...prefix, node]
        if (node.path === path) return next
        if (node.children) {
          const found = walk(node.children, next)
          if (found) return found
        }
      }
      return null
    }
    return walk(menuTree.value, []) || []
  }

  return {
    menuTree,
    routes,
    addedNames,
    loaded,
    generateRoutes,
    addRoutes,
    removeRoutes,
    reset,
    homePath,
    trail,
  }
})
