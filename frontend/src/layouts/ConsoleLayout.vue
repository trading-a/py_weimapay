<script setup lang="ts">
import { computed, onMounted, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowDown, Bell, Cellphone, DataAnalysis, Fold, Grid,
  RefreshLeft, Setting, Shop, SwitchButton, Tickets, User, Picture, TrendCharts, OfficeBuilding, Reading, Download,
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
const sidebarOpen = ref(false)
const site = ref<any>({ environment: 'development' })

const hasMerchant = computed(() => Boolean(auth.merchant))
const currentLabel = computed(() => {
  if (auth.me?.platform_admin_entry && !hasMerchant.value) return '平台管理账号'
  return auth.merchant?.name || '个人账号'
})
const roleLabel = computed(() => {
  if (auth.me?.platform_admin_entry && !hasMerchant.value) return '平台员工账号'
  return auth.me?.active_scope.merchant?.role_label
})
const initial = computed(() => (auth.displayName || 'U').slice(0, 1))
const pageTitle = computed(() => (route.meta.title as string) || '商户控制台')

interface NavLink { label: string; icon: Component; to?: string; href?: string; need?: string }
interface NavGroup { label: string; items: NavLink[]; externalItems?: NavLink[] }

const navGroups = computed<NavGroup[]>(() => {
  const run: NavGroup[] = []
  if (hasMerchant.value) {
    run.push({ label: '商户经营', items: [
      { to: '/console', label: '经营概览', icon: DataAnalysis },
      { to: '/console/statistics', label: '数据统计', icon: TrendCharts, need: 'merchant:stats:read' },
      { to: '/console/payments', label: '支付订单', icon: Tickets, need: 'merchant:payments:read' },
      { to: '/console/qrcodes', label: '二维码管理', icon: Picture, need: 'merchant:qrcodes:read' },
      { to: '/console/refunds', label: '退款记录', icon: RefreshLeft, need: 'merchant:refunds:read' },
      { to: '/console/notifications', label: '通知记录', icon: Bell, need: 'merchant:notifications:read' },
      { to: '/console/app-push', label: '到账监控', icon: Cellphone, need: 'merchant:notifications:read' },
    ] })
    run.push({ label: '接入与团队', items: [
      { to: '/console/apps', label: '应用管理', icon: Grid, need: 'merchant:apps:read' },
      { to: '/console/members', label: '成员管理', icon: User, need: 'merchant:members:read' },
      { to: '/console/settings', label: '商户设置', icon: Setting, need: 'merchant:settings:manage' },
    ] })
    run.push({ label: '接入帮助', items: [], externalItems: [
      { href: '/docs/api', label: '接口文档', icon: Reading },
      { href: '/downloads', label: '工具下载', icon: Download },
    ] })
  }
  return run.map((group) => ({
    ...group,
    items: group.items.filter((item) => !item.need || auth.can(item.need)),
  })).filter((group) => group.items.length || group.externalItems?.length)
})

function isActive(path: string): boolean {
  if (path === '/console') return route.path === '/console'
  return route.path.startsWith(path)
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

watch(() => route.fullPath, () => { sidebarOpen.value = false })
onMounted(async () => {
  try { site.value = await http.get('/site') } catch { /* optional */ }
})
</script>

<template>
  <div class="console-shell">
    <div class="mobile-overlay" :class="{ show: sidebarOpen }" @click="sidebarOpen = false"></div>
    <aside class="sidebar" :class="{ open: sidebarOpen }">
      <router-link class="side-brand" to="/"><BrandMark light /><span class="side-brand-text">微码支付<small>WEIMAPAY CONSOLE</small></span></router-link>

      <div class="workspace">
        <span class="workspace-caption">当前工作空间</span>
        <el-dropdown v-if="hasMerchant || !auth.me?.platform_admin_entry" trigger="click" @command="workspaceCommand">
          <button class="workspace-btn">
            <span class="workspace-glyph">商</span>
            <span class="workspace-name">{{ currentLabel }}<small>{{ roleLabel }}</small></span>
            <ArrowDown class="workspace-arrow" />
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-for="m in auth.me?.memberships || []" :key="m.id" :command="{ type: 'merchant', merchant_id: m.id }" :disabled="auth.merchant?.id === m.id">
                <span>{{ m.name }} <small class="muted">{{ m.role_label }}</small></span>
              </el-dropdown-item>
              <el-dropdown-item v-if="!auth.me?.platform_admin_entry" divided command="__new">＋ 创建商户</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <div v-else class="workspace-btn platform-workspace">
          <span class="workspace-glyph">平</span>
          <span class="workspace-name">{{ currentLabel }}<small>{{ roleLabel }}</small></span>
        </div>
      </div>

      <a v-if="auth.me?.platform_admin_entry" href="/api/auth/platform-entry" target="_blank" rel="noopener" class="platform-entry">
        <OfficeBuilding class="nav-icon" /><div><b>平台管理</b><small>进入独立平台运营后台 ↗</small></div>
      </a>

      <nav class="side-nav">
        <div v-for="group in navGroups" :key="group.label" class="nav-group">
          <span class="nav-caption">{{ group.label }}</span>
          <router-link v-for="item in group.items" :key="item.to" :to="item.to || ''" class="nav-item" :class="{ active: isActive(item.to || '') }">
            <component :is="item.icon" class="nav-icon" /><span>{{ item.label }}</span>
            <i v-if="isActive(item.to || '')"></i>
          </router-link>
          <a v-for="item in group.externalItems || []" :key="item.href" :href="item.href" target="_blank" rel="noopener" class="nav-item">
            <component :is="item.icon" class="nav-icon" /><span>{{ item.label }}</span><span class="nav-ext">↗</span>
          </a>
        </div>
        <router-link v-if="!hasMerchant && !auth.me?.platform_admin_entry" to="/console" class="nav-item"><Shop class="nav-icon" /><span>创建商户</span></router-link>
      </nav>

      <div class="side-bottom">
        <div class="env-badge"><i></i><div><b>{{ site.environment === 'production' ? '正式环境' : '测试模式' }}</b><small>{{ site.environment === 'production' ? '当前处于正式环境' : '测试付款不会真实扣款' }}</small></div></div>
        <el-dropdown trigger="click" @command="(cmd: string) => cmd === 'logout' ? logout() : router.push(cmd)">
          <button class="user-chip"><span class="avatar">{{ initial }}</span><span class="user-chip-text"><b>{{ auth.displayName }}</b><small>{{ auth.me?.user.email }}</small></span><ArrowDown class="user-arrow" /></button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="/">返回门户网站</el-dropdown-item>
              <el-dropdown-item command="/console/account">账号设置</el-dropdown-item>
              <el-dropdown-item divided command="logout"><SwitchButton style="width:13px;margin-right:6px" />退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </aside>

    <div class="main-wrap">
      <header class="topbar">
        <div class="top-left"><button class="icon-btn mobile-menu" @click="sidebarOpen = true"><Fold /></button><div><span class="top-eyebrow">{{ auth.me?.platform_admin_entry && !hasMerchant ? '平台管理' : '商户控制台' }}</span><h2>{{ pageTitle }}</h2></div><AppScopePicker v-if="route.meta.appScope && hasMerchant" /></div>
        <div class="top-right">
          <a href="/docs" target="_blank" rel="noopener" class="top-link">接口文档</a>
          <a href="/downloads" target="_blank" rel="noopener" class="top-link">工具下载</a>
          <router-link to="/" class="top-link">官网</router-link>
          <span class="top-divider"></span>
          <span class="top-date">{{ new Date().toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' }) }}</span>
          <el-dropdown trigger="click" @command="(cmd: string) => cmd === 'logout' ? logout() : router.push(cmd)">
            <button class="top-avatar">{{ initial }}</button>
            <template #dropdown><el-dropdown-menu><el-dropdown-item command="/">返回门户</el-dropdown-item><el-dropdown-item command="/console/account">账号设置</el-dropdown-item><el-dropdown-item divided command="logout">退出登录</el-dropdown-item></el-dropdown-menu></template>
          </el-dropdown>
        </div>
      </header>
      <main class="page-body"><router-view v-slot="{ Component }"><transition name="page" mode="out-in"><component :is="Component" :key="route.fullPath" /></transition></router-view></main>
      <footer class="console-footer"><span>© 2026 微码支付</span><span>商户控制台</span></footer>
    </div>
  </div>
</template>

<style scoped>
.console-shell { min-height:100vh; background:#f3f1e9; }
.sidebar { position:fixed; z-index:30; left:0; top:0; bottom:0; width:242px; display:flex; flex-direction:column; background:var(--green-950); color:#e8efe6; padding:25px 16px 17px; overflow-y:auto; }
.sidebar { scrollbar-width:thin; scrollbar-color:rgba(255,255,255,.18) transparent; }
.sidebar::-webkit-scrollbar { width:6px; }
.sidebar::-webkit-scrollbar-thumb { background:rgba(255,255,255,.18); border-radius:99px; }
.sidebar::-webkit-scrollbar-track { background:transparent; }
.side-brand { display:flex; align-items:center; gap:11px; padding:0 8px 24px; }
.side-brand-text { font-size:17px; font-weight:700; letter-spacing:-.02em; color:#f8f5eb; }
.side-brand-text small { display:block; margin-top:3px; color:#728e7f; font-size:8px; font-weight:600; letter-spacing:.15em; }
.workspace { margin-bottom:15px; }
.workspace-caption,.nav-caption { display:block; padding:0 9px; font-size:9px; letter-spacing:.13em; color:#6f897b; font-weight:600; text-transform:uppercase; margin-bottom:8px; }
.workspace-btn { width:100%; display:flex; align-items:center; gap:9px; text-align:left; border:1px solid rgba(255,255,255,.095); background:rgba(255,255,255,.045); color:#eff3e9; padding:10px; border-radius:11px; cursor:pointer; }
.workspace-btn:hover { background:rgba(255,255,255,.075); }
.workspace-glyph { flex:0 0 29px; height:29px; display:grid; place-items:center; background:#d99a6d; color:#292117; border-radius:8px; font-weight:750; font-size:12px; }
.workspace-name { flex:1; min-width:0; font-size:12px; font-weight:650; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.workspace-name small { display:block; color:#87a192; font-size:9px; font-weight:400; margin-top:3px; }
.workspace-arrow { width:11px; color:#789284; }
.platform-entry { display:flex; align-items:center; gap:10px; padding:11px 12px; margin-bottom:14px; border-radius:10px; background:linear-gradient(135deg, #d39a6d, #c58a5e); color:#271f16; transition:.16s; }
.platform-entry:hover { filter:brightness(1.06); transform:translateY(-1px); }
.platform-entry .nav-icon { flex:0 0 auto; opacity:1; width:17px; height:17px; }
.platform-entry b { display:block; font-size:12px; font-weight:750; letter-spacing:.02em; }
.platform-entry small { display:block; font-size:9px; color:#523f2c; margin-top:3px; }
.side-nav { flex:1; padding-top:5px; }
.nav-group { margin-bottom:22px; }
.nav-item { position:relative; display:flex; align-items:center; gap:10px; height:38px; padding:0 11px; margin-bottom:3px; border-radius:9px; color:#9ab1a2; font-size:12px; font-weight:500; transition:.15s; }
.nav-item:hover { color:#f0f4ea; background:rgba(255,255,255,.045); }
.nav-item.active { color:#fff; background:rgba(255,255,255,.085); font-weight:650; }
.nav-item.active i { position:absolute; left:0; top:11px; bottom:11px; width:2px; border-radius:2px; background:#dfa171; }
.nav-ext { margin-left:auto; color:#718b7c; font-size:11px; }
.nav-icon { width:15px; height:15px; opacity:.75; } .nav-item.active .nav-icon { opacity:1; color:#e6b48f; }
.side-bottom { margin-top:auto; }
.env-badge { display:flex; align-items:center; gap:9px; padding:11px 10px; border:1px solid rgba(255,255,255,.07); border-radius:10px; margin-bottom:12px; }
.env-badge > i { width:6px; height:6px; border-radius:50%; background:#dba075; box-shadow:0 0 0 4px rgba(219,160,117,.1); }
.env-badge b { display:block; font-size:10px; color:#c7d7cb; font-weight:600; } .env-badge small { display:block; font-size:9px; color:#728e7f; margin-top:3px; }
.user-chip { width:100%; border:0; background:transparent; display:flex; align-items:center; gap:9px; padding:8px 6px; color:#dce8df; text-align:left; cursor:pointer; border-radius:9px; }
.user-chip:hover { background:rgba(255,255,255,.04); }
.avatar,.top-avatar { display:grid; place-items:center; flex:0 0 auto; width:31px; height:31px; border-radius:10px; background:#e6d8c9; color:#29483b; font-weight:700; font-size:12px; }
.user-chip-text { flex:1; min-width:0; } .user-chip-text b { display:block; font-size:11px; font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; } .user-chip-text small { display:block; font-size:9px; color:#779081; margin-top:2px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.user-arrow { width:10px; color:#708a7c; }
.main-wrap { margin-left:242px; min-height:100vh; display:flex; flex-direction:column; }
.topbar { height:78px; flex:0 0 auto; padding:0 36px; display:flex; align-items:center; justify-content:space-between; background:rgba(248,247,242,.75); border-bottom:1px solid var(--line); backdrop-filter:blur(8px); }
.top-left { display:flex; align-items:center; gap:12px; }
.top-eyebrow { display:block; font-size:8px; letter-spacing:.14em; font-weight:700; color:#89978d; margin-bottom:4px; }
.top-left h2 { font-family:var(--sans); margin:0; font-size:15px; font-weight:650; letter-spacing:-.01em; }
.top-right { display:flex; align-items:center; gap:16px; }
.top-link { color:#69766d; font-size:12px; } .top-link:hover { color:var(--green-700); }
.top-divider { width:1px; height:16px; background:#dad8ce; }
.top-date { color:#8a948c; font-size:11px; }
.top-avatar { border:0; width:29px; height:29px; cursor:pointer; border-radius:9px; background:#dfe8df; }
.page-body { flex:1; padding:30px 36px 38px; max-width:1600px; width:100%; margin:0 auto; }
.console-footer { display:flex; justify-content:space-between; padding:0 36px 22px; color:#9ba29b; font-size:10px; }
.mobile-menu { display:none; background:transparent; border:0; cursor:pointer; width:22px; color:#55645a; }
.mobile-overlay { display:none; }
@media(max-width:960px){
  .sidebar { transform:translateX(-100%); transition:transform .25s ease; box-shadow:20px 0 50px rgba(0,0,0,.25); }
  .sidebar.open { transform:translateX(0); }
  .mobile-overlay.show { display:block; position:fixed; inset:0; z-index:25; background:rgba(8,25,19,.46); }
  .main-wrap { margin-left:0; }
  .mobile-menu { display:block; }
  .topbar { padding:0 20px; height:68px; }
  .page-body { padding:23px 20px 30px; }
  .console-footer { padding:0 20px 20px; }
  .top-date,.top-divider,.top-link { display:none; }
}
</style>
