import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: (to, _from, savedPosition) => {
    if (savedPosition) return savedPosition
    if (to.hash && to.path === '/') return { el: to.hash, top: 16 }
    return { top: 0 }
  },
  routes: [
    { path: '/', name: 'portal', component: () => import('../views/Portal.vue') },
    { path: '/downloads', name: 'downloads', component: () => import('../views/Downloads.vue'), meta: { title: '下载中心' } },
    { path: '/docs', redirect: '/docs/api' },
    { path: '/docs/:slug', name: 'docs', component: () => import('../views/Docs.vue'), meta: { title: '接口文档' } },
    { path: '/login', name: 'login', component: () => import('../views/Login.vue'), meta: { guest: true } },
    { path: '/register', name: 'register', component: () => import('../views/Register.vue'), meta: { guest: true } },
    {
      path: '/console',
      component: () => import('../layouts/ConsoleLayout.vue'),
      meta: { auth: true },
      children: [
        { path: '', name: 'dashboard', component: () => import('../views/console/Dashboard.vue'), meta: { title: '经营概览', appScope: true } },
        {
          path: 'statistics',
          name: 'statistics',
          component: () => import('../views/console/Statistics.vue'),
          meta: { title: '数据统计', appScope: true },
        },
        {
          path: 'qrcodes',
          name: 'qrcodes',
          component: () => import('../views/console/QrCodes.vue'),
          meta: { title: '二维码管理', appScope: true },
        },
        {
          path: 'payments',
          name: 'payments',
          component: () => import('../views/console/Payments.vue'),
          meta: { title: '支付订单', appScope: true },
        },
        {
          path: 'wallet',
          name: 'wallet',
          component: () => import('../views/console/Wallet.vue'),
          meta: { title: '账户充值' },
        },
        {
          path: 'payments/:id',
          name: 'payment-detail',
          component: () => import('../views/console/PaymentDetail.vue'),
          meta: { title: '支付单详情' },
        },
        {
          path: 'refunds',
          name: 'refunds',
          component: () => import('../views/console/Refunds.vue'),
          meta: { title: '退款记录', appScope: true },
        },
        {
          path: 'notifications',
          name: 'notifications',
          component: () => import('../views/console/Notifications.vue'),
          meta: { title: '通知记录', appScope: true },
        },
        {
          path: 'app-push',
          name: 'app-push',
          component: () => import('../views/console/AppPush.vue'),
          meta: { title: '到账监控', appScope: true },
        },
        {
          path: 'apps',
          name: 'apps',
          component: () => import('../views/console/Apps.vue'),
          meta: { title: '应用管理' },
        },
        {
          path: 'account',
          name: 'account',
          component: () => import('../views/console/Account.vue'),
          meta: { title: '账号设置' },
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('../views/console/Settings.vue'),
          meta: { title: '商户设置' },
        },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) await auth.fetchMe()
  if (to.meta.auth && !auth.me) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.meta.guest && auth.me) return { name: 'dashboard' }
  return true
})

export default router
