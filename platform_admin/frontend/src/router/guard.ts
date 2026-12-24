import type { Router } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { usePermissionStore } from '@/stores/permission'

const WHITE_LIST = ['/login', '/sso', '/403', '/404']
const APP_TITLE = '微码支付平台运营后台'

export function setupRouterGuard(router: Router) {
  router.beforeEach(async (to) => {
    const auth = useAuthStore()
    const permission = usePermissionStore()
    if (to.path === '/sso') return true

    const authorizedHome = () =>
      permission.routes.some((route) => route.path === '/dashboard')
        ? '/dashboard'
        : permission.homePath()

    if (auth.accessToken) {
      if (to.path === '/login') return { path: '/' }
      if (!permission.loaded) {
        try {
          await auth.fetchMe()
          await permission.generateRoutes()
          permission.addRoutes(router)
          const needsHome =
            to.path === '/' ||
            (to.path === '/dashboard' &&
              !permission.routes.some((route) => route.path === '/dashboard'))
          if (needsHome) return { path: authorizedHome(), replace: true }
          return { path: to.path, query: to.query, hash: to.hash, replace: true }
        } catch {
          auth.reset()
          permission.reset()
          return { path: '/login', query: { redirect: to.fullPath } }
        }
      }
      if (
        to.path === '/' ||
        (to.path === '/dashboard' &&
          !permission.routes.some((route) => route.path === '/dashboard'))
      ) {
        return { path: authorizedHome(), replace: true }
      }
      return true
    }

    if (WHITE_LIST.includes(to.path)) return true
    return { path: '/login', query: { redirect: to.fullPath } }
  })

  router.afterEach((to) => {
    document.title = to.meta.title ? `${String(to.meta.title)} - ${APP_TITLE}` : APP_TITLE
  })
}
