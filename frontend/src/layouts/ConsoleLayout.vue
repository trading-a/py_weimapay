<script setup lang="ts">
import { computed, onMounted, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowDown, Bell, Cellphone, DataAnalysis, Download, Expand, Fold, Grid,
  OfficeBuilding, Picture, Reading, RefreshLeft, Setting, Shop, SwitchButton,
  Tickets, TrendCharts, User,
} from '@element-plus/icons-vue'
import BrandMark from '../components/BrandMark.vue'
import AppScopePicker from '../components/AppScopePicker.vue'
import { useAuthStore } from '../stores/auth'
import { useAppScopeStore } from '../stores/appScope'
import http from '../api/http'

const auth = useAuthStore()
const appScope = useAppScopeStore()
const route = useRoute()
const router = useRouter()
const collapsed = ref(false)
const mobileOpen = ref(false)
const site = ref<any>({ environment: 'development' })

const hasMerchant = computed(() => Boolean(auth.merchant))
const canCreateMerchant = computed(() => auth.me?.features?.allow_merchant_registration !== false)
const currentLabel = computed(() => {
  if (auth.me?.platform_admin_entry && !hasMerchant.value) return '平台管理账号'
  return auth.merchant?.name || '个人账号'
})
const roleLabel = computed(() => {
  if (auth.me?.platform_admin_entry && !hasMerchant.value) return '平台员工账号'
  return auth.me?.active_scope.merchant?.role_label
})
const initial = computed(() => (auth.displayName || 'U').slice(0, 1))

interface NavLink { label: string; icon: Component; to?: string; href?: string; need?: string }
interface NavGroup { label: string; icon: Component; items: NavLink[]; externalItems?: NavLink[] }

const navGroups = computed<NavGroup[]>(() => {
  const run: NavGroup[] = []
  if (hasMerchant.value) {
    run.push({ label: '商户经营', icon: DataAnalysis, items: [
      { to: '/console', label: '经营概览', icon: DataAnalysis },
      { to: '/console/statistics', label: '数据统计', icon: TrendCharts, need: 'merchant:stats:read' },
      { to: '/console/payments', label: '支付订单', icon: Tickets, need: 'merchant:payments:read' },
      { to: '/console/qrcodes', label: '二维码管理', icon: Picture, need: 'merchant:qrcodes:read' },
      { to: '/console/refunds', label: '退款记录', icon: RefreshLeft, need: 'merchant:refunds:read' },
      { to: '/console/notifications', label: '通知记录', icon: Bell, need: 'merchant:notifications:read' },
      { to: '/console/app-push', label: '到账监控', icon: Cellphone, need: 'merchant:notifications:read' },
    ] })
    run.push({ label: '接入与团队', icon: Grid, items: [
      { to: '/console/apps', label: '应用管理', icon: Grid, need: 'merchant:apps:read' },
      { to: '/console/members', label: '成员管理', icon: User, need: 'merchant:members:read' },
      { to: '/console/settings', label: '商户设置', icon: Setting, need: 'merchant:settings:manage' },
    ] })
    run.push({ label: '接入帮助', icon: Reading, items: [], externalItems: [
      { href: '/docs/api', label: '接口文档', icon: Reading },
      { href: '/downloads', label: '工具下载', icon: Download },
    ] })
  }
  return run.map((group) => ({
    ...group,
    items: group.items.filter((item) => !item.need || auth.can(item.need)),
  })).filter((group) => group.items.length || group.externalItems?.length)
})

const openGroups = computed(() => navGroups.value.map((group) => group.label))
const activePath = computed(() => {
  if (route.path === '/console') return '/console'
  const paths = navGroups.value.flatMap((group) => group.items)
    .map((item) => item.to)
    .filter((path): path is string => Boolean(path))
  return paths.filter((path) => route.path === path || route.path.startsWith(`${path}/`))
    .sort((a, b) => b.length - a.length)[0] || ''
})

function onMenuSelect(path: string) {
  mobileOpen.value = false
  if (!path) return
  if (path.startsWith('/docs') || path.startsWith('/downloads')) {
    window.open(path, '_blank', 'noopener')
    return
  }
  if (path !== route.path) router.push(path)
}

function openMobile() {
  collapsed.value = false
  mobileOpen.value = true
}

async function switchContext(kind: string, merchantId?: number) {
  if (kind === 'merchant' && auth.merchant?.id === merchantId) return
  try {
    appScope.reset()
    await auth.switchScope(kind, merchantId)
    window.location.assign('/console')
  } catch (e) { ElMessage.error((e as Error).message) }
}

function workspaceCommand(command: any) {
  if (command === '__new') {
    if (auth.me?.platform_admin_entry) return
    if (!canCreateMerchant.value) {
      ElMessage.warning('平台暂未开放新商户注册')
      return
    }
    router.push({ path: '/console', query: { new: '1' } })
    return
  }
  switchContext(command.type, command.merchant_id)
}

async function logout() {
  appScope.reset()
  await auth.logout()
  router.push('/login')
}

function accountCommand(command: string) {
  if (command === 'logout') void logout()
  else router.push(command)
}

watch(() => route.fullPath, () => { mobileOpen.value = false })
onMounted(async () => {
  try { site.value = await http.get('/site') } catch { /* optional */ }
})
</script>

<template>
  <div class="console-shell">
    <div class="console-mask" :class="{ show: mobileOpen }" @click="mobileOpen = false"></div>
    <aside class="console-sidebar" :class="{ collapsed, 'mobile-open': mobileOpen }">
      <router-link class="console-brand" to="/">
        <BrandMark light class="console-brand-mark" />
        <span v-if="!collapsed" class="console-brand-text">微码支付<small>商户控制台</small></span>
      </router-link>

      <div v-if="!collapsed" class="console-workspace">
        <span class="console-workspace-caption">当前工作空间</span>
        <el-dropdown
          v-if="hasMerchant || !auth.me?.platform_admin_entry"
          trigger="click"
          class="console-workspace-dropdown"
          popper-class="console-popper"
          @command="workspaceCommand"
        >
          <button class="console-workspace-button" type="button">
            <span class="console-workspace-glyph">商</span>
            <span class="console-workspace-name">{{ currentLabel }}<small>{{ roleLabel }}</small></span>
            <el-icon><ArrowDown /></el-icon>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item
                v-for="m in auth.me?.memberships || []"
                :key="m.id"
                :command="{ type: 'merchant', merchant_id: m.id }"
                :disabled="auth.merchant?.id === m.id"
              >
                <span>{{ m.name }} <small class="console-muted">{{ m.role_label }}</small></span>
              </el-dropdown-item>
              <el-dropdown-item v-if="!auth.me?.platform_admin_entry && canCreateMerchant" divided command="__new">＋ 创建商户</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <div v-else class="console-workspace-button console-workspace-button--static">
          <span class="console-workspace-glyph console-workspace-glyph--platform">平</span>
          <span class="console-workspace-name">{{ currentLabel }}<small>{{ roleLabel }}</small></span>
        </div>
      </div>

      <a
        v-if="auth.me?.platform_admin_entry"
        href="/api/auth/platform-entry"
        target="_blank"
        rel="noopener"
        class="console-platform-link"
        :title="collapsed ? '进入平台运营后台' : undefined"
      >
        <el-icon><OfficeBuilding /></el-icon>
        <span v-if="!collapsed" class="console-platform-link__text"><b>平台管理</b><small>进入独立平台运营后台</small></span>
      </a>

      <el-scrollbar class="console-menu-scroll">
        <el-menu
          :default-active="activePath"
          :default-openeds="openGroups"
          :collapse="collapsed"
          :collapse-transition="false"
          popper-class="console-menu-popper"
          @select="onMenuSelect"
        >
          <el-sub-menu v-for="group in navGroups" :key="group.label" :index="group.label">
            <template #title>
              <el-icon><component :is="group.icon" /></el-icon>
              <span>{{ group.label }}</span>
            </template>
            <el-menu-item v-for="item in group.items" :key="item.to" :index="item.to">
              <el-icon><component :is="item.icon" /></el-icon>
              <template #title>{{ item.label }}</template>
            </el-menu-item>
            <el-menu-item v-for="item in group.externalItems || []" :key="item.href" :index="item.href">
              <el-icon><component :is="item.icon" /></el-icon>
              <template #title>{{ item.label }}</template>
            </el-menu-item>
          </el-sub-menu>
          <el-menu-item v-if="!hasMerchant && !auth.me?.platform_admin_entry && canCreateMerchant" index="/console">
            <el-icon><Shop /></el-icon>
            <template #title>创建商户</template>
          </el-menu-item>
        </el-menu>
      </el-scrollbar>

      <div v-if="!collapsed" class="console-sidebar-footer">
        <i :class="{ production: site.environment === 'production' }"></i>
        <div>
          <b>{{ site.environment === 'production' ? '正式环境' : '测试模式' }}</b>
          <small>{{ site.environment === 'production' ? '当前处于正式环境' : '测试付款不会真实扣款' }}</small>
        </div>
      </div>
    </aside>

    <div class="console-body">
      <header class="console-navbar">
        <div class="console-navbar-left">
          <el-button
            text
            class="console-sidebar-toggle console-desktop-toggle"
            aria-label="折叠或展开侧边栏"
            @click="collapsed = !collapsed"
          >
            <el-icon :size="18"><Expand v-if="collapsed" /><Fold v-else /></el-icon>
          </el-button>
          <el-button
            text
            class="console-sidebar-toggle console-mobile-toggle"
            aria-label="打开菜单"
            @click="openMobile"
          >
            <el-icon :size="18"><Fold /></el-icon>
          </el-button>
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/console' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item v-if="route.meta.title">{{ route.meta.title }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="console-navbar-right">
          <AppScopePicker v-if="route.meta.appScope && hasMerchant" />
          <span class="console-env-chip" :class="{ production: site.environment === 'production' }">
            <i></i>{{ site.environment === 'production' ? '正式环境' : '测试模式' }}
          </span>
          <el-dropdown trigger="click" popper-class="console-popper" @command="accountCommand">
            <button class="console-user-chip" type="button">
              <el-avatar :size="30" class="console-avatar">{{ initial }}</el-avatar>
              <span class="console-user-name">{{ auth.displayName }}</span>
              <el-icon><ArrowDown /></el-icon>
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="/">返回门户网站</el-dropdown-item>
                <el-dropdown-item command="/console/account">账号设置</el-dropdown-item>
                <el-dropdown-item divided command="logout">
                  <el-icon style="margin-right: 6px"><SwitchButton /></el-icon>退出登录
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>
      <main class="console-main">
        <router-view v-slot="{ Component }">
          <transition name="page" mode="out-in">
            <component :is="Component" :key="route.fullPath" />
          </transition>
        </router-view>
      </main>
    </div>
  </div>
</template>

<style scoped>
.console-shell {
  display: flex;
  height: 100vh;
  overflow: hidden;
  background: var(--console-bg);
}
.console-sidebar {
  display: flex;
  width: 220px;
  flex-shrink: 0;
  flex-direction: column;
  overflow: hidden;
  background: linear-gradient(180deg, #1e293b 0%, #0f172a 100%);
  transition: width 0.2s ease;
  z-index: 110;
}
.console-sidebar.collapsed { width: 64px; }
.console-brand {
  display: flex;
  height: 60px;
  flex-shrink: 0;
  align-items: center;
  gap: 10px;
  padding: 0 16px;
  border-bottom: 1px solid rgba(148, 163, 184, 0.12);
}
.console-sidebar.collapsed .console-brand { justify-content: center; padding: 0; }
.console-brand-mark {
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  border-radius: 4px;
  background: linear-gradient(135deg, #3b82f6, #06b6d4) !important;
  color: #fff !important;
}
.console-brand-text {
  display: flex;
  flex-direction: column;
  color: #f8fafc;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.2;
  white-space: nowrap;
}
.console-brand-text small {
  margin-top: 2px;
  color: #94a3b8;
  font-size: 11px;
  font-weight: 400;
  letter-spacing: 0.08em;
}
.console-workspace { padding: 12px 12px 4px; }
.console-sidebar.collapsed .console-workspace { display: none; }
.console-workspace-caption { display: block; margin: 0 4px 6px; color: #94a3b8; font-size: 11px; }
.console-workspace-dropdown { width: 100%; }
.console-workspace-button {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 8px;
  padding: 8px;
  color: #e2e8f0;
  text-align: left;
  cursor: pointer;
  background: rgba(148, 163, 184, 0.08);
  border: 1px solid rgba(148, 163, 184, 0.12);
  border-radius: 4px;
}
button.console-workspace-button:hover { background: rgba(148, 163, 184, 0.16); }
.console-workspace-button--static { cursor: default; }
.console-workspace-glyph {
  display: grid;
  width: 26px;
  height: 26px;
  flex: 0 0 auto;
  place-items: center;
  color: #dbeafe;
  font-size: 12px;
  font-weight: 700;
  background: #2563eb;
  border-radius: 4px;
}
.console-workspace-glyph--platform { background: #475569; color: #f8fafc; }
.console-workspace-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.console-workspace-name small {
  display: block;
  margin-top: 2px;
  overflow: hidden;
  color: #94a3b8;
  font-size: 10px;
  font-weight: 400;
  text-overflow: ellipsis;
}
.console-platform-link {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 12px 4px;
  padding: 9px 10px;
  color: #dbeafe;
  font-size: 12px;
  background: rgba(37, 99, 235, 0.2);
  border: 1px solid rgba(96, 165, 250, 0.25);
  border-radius: 4px;
  transition: background 0.15s ease;
}
.console-platform-link:hover { color: #fff; background: rgba(37, 99, 235, 0.36); }
.console-sidebar.collapsed .console-platform-link { justify-content: center; margin: 10px 10px 4px; padding: 9px 0; }
.console-platform-link__text { min-width: 0; }
.console-platform-link__text b { display: block; font-weight: 600; }
.console-platform-link__text small { display: block; margin-top: 2px; color: #93c5fd; font-size: 10px; }
.console-menu-scroll { flex: 1; min-height: 0; padding: 8px; }
.console-sidebar :deep(.el-menu) {
  width: 100%;
  border-right: 0;
  background: transparent;
  --el-menu-bg-color: transparent;
  --el-menu-text-color: #cbd5e1;
  --el-menu-active-color: #ffffff;
  --el-menu-hover-bg-color: rgba(148, 163, 184, 0.12);
  --el-menu-item-height: 42px;
  --el-menu-sub-item-height: 40px;
  --el-menu-base-level-padding: 14px;
}
.console-sidebar :deep(.el-sub-menu__title) {
  height: 42px;
  margin-bottom: 2px;
  border-radius: 4px;
  font-size: 13px;
  font-weight: 600;
}
.console-sidebar :deep(.el-menu-item) {
  height: 40px;
  min-width: 0;
  margin-bottom: 3px;
  border-radius: 4px;
  font-size: 13px;
  line-height: 40px;
}
.console-sidebar :deep(.el-sub-menu .el-menu-item) { padding-left: 36px !important; }
.console-sidebar :deep(.el-menu-item.is-active) {
  font-weight: 600;
  background: linear-gradient(90deg, rgba(37, 99, 235, 0.95), rgba(37, 99, 235, 0.58)) !important;
}
.console-sidebar :deep(.el-menu--collapse) { width: 48px; }
.console-sidebar :deep(.el-menu--collapse .el-menu-item),
.console-sidebar :deep(.el-menu--collapse .el-sub-menu__title) { justify-content: center; padding: 0 !important; }
.console-sidebar :deep(.el-menu--collapse .el-sub-menu .el-menu-item) { padding-left: 0 !important; }
.console-sidebar-footer {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 12px 12px;
  padding: 10px;
  color: #cbd5e1;
  border-top: 1px solid rgba(148, 163, 184, 0.14);
}
.console-sidebar-footer i,
.console-env-chip i { width: 7px; height: 7px; flex: 0 0 auto; background: #f59e0b; border-radius: 50%; }
.console-sidebar-footer i.production,
.console-env-chip.production i { background: #22c55e; }
.console-sidebar-footer b { display: block; font-size: 11px; font-weight: 600; }
.console-sidebar-footer small { display: block; margin-top: 2px; color: #94a3b8; font-size: 10px; line-height: 1.5; }
.console-body { display: flex; min-width: 0; flex: 1; flex-direction: column; }
.console-navbar {
  display: flex;
  height: 60px;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 20px 0 12px;
  background: var(--console-panel);
  border-bottom: 1px solid var(--console-border);
}
.console-navbar-left,
.console-navbar-right { display: flex; min-width: 0; align-items: center; gap: 12px; }
.console-navbar-left { min-width: 0; }
.console-sidebar-toggle { color: var(--console-text-2); }
.console-mobile-toggle { display: none; }
.console-navbar :deep(.el-breadcrumb__inner) { color: var(--console-text-2); font-size: 13px; font-weight: 400; }
.console-navbar :deep(.el-breadcrumb__item:last-child .el-breadcrumb__inner) { color: var(--console-text-1); font-weight: 600; }
.console-navbar :deep(.el-breadcrumb__separator) { color: #94a3b8; }
.console-env-chip {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  color: var(--console-text-2);
  font-size: 12px;
  background: var(--console-panel-2);
  border: 1px solid var(--console-border);
  border-radius: 4px;
  white-space: nowrap;
}
.console-user-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  color: var(--console-text-2);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;
  transition: background 0.15s ease;
}
.console-user-chip:hover { background: var(--console-hover); }
.console-avatar { flex: 0 0 auto; color: #fff; font-weight: 700; background: linear-gradient(135deg, #2563eb, #06b6d4); }
.console-user-name {
  max-width: 120px;
  overflow: hidden;
  color: var(--console-text-1);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.console-main {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 18px;
  background: var(--console-bg);
}
.console-mask { display: none; }
.page-enter-active,
.page-leave-active { transition: opacity 0.15s ease; }
.page-enter-from,
.page-leave-to { opacity: 0; }

@media (max-width: 1100px) {
  .console-env-chip { display: none; }
}
@media (max-width: 900px) {
  .console-sidebar {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    width: 220px !important;
    transform: translateX(-100%);
    transition: transform 0.2s ease;
  }
  .console-sidebar.mobile-open { transform: translateX(0); }
  .console-desktop-toggle { display: none; }
  .console-mobile-toggle { display: inline-flex; }
  .console-mask.show {
    position: fixed;
    z-index: 100;
    inset: 0;
    display: block;
    background: rgba(15, 23, 42, 0.46);
  }
  .console-navbar { padding: 0 12px; }
  .console-main { padding: 14px; }
  .console-navbar-right { gap: 8px; }
}
@media (max-width: 600px) {
  .console-user-name { display: none; }
  .console-navbar :deep(.el-breadcrumb__item:first-child),
  .console-navbar :deep(.el-breadcrumb__separator:first-of-type) { display: none; }
  .console-user-chip { padding: 3px; }
  .console-main { padding: 12px; }
}
</style>
