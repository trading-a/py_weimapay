<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Connection, Document, Download, Guide, Monitor, Wallet } from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'
import BrandMark from './BrandMark.vue'

withDefaults(defineProps<{ siteName?: string }>(), { siteName: '微码支付' })

const auth = useAuthStore()
const route = useRoute()
const mobileOpen = ref(false)

const sections = [
  { label: '产品能力', anchor: '#capabilities', icon: Guide, tone: 'sage' },
  { label: '接入流程', anchor: '#flow', icon: Connection, tone: 'teal' },
  { label: '费用与结算', anchor: '#pricing', icon: Wallet, tone: 'warm' },
]
const docsActive = computed(() => route.path.startsWith('/docs'))
const downloadsActive = computed(() => route.path.startsWith('/downloads'))

function closeMobile() {
  mobileOpen.value = false
}
</script>

<template>
  <header class="site-nav">
    <div class="nav-inner">
      <router-link to="/" class="brand"><BrandMark /><span>{{ siteName }}<small>WEIMAPAY</small></span></router-link>
      <nav class="desktop-nav" aria-label="主导航">
        <router-link v-for="item in sections" :key="item.anchor" :to="{ path: '/', hash: item.anchor }">
          <span class="nav-icon" :class="item.tone" aria-hidden="true"><component :is="item.icon" /></span>
          <span>{{ item.label }}</span>
        </router-link>
        <router-link to="/docs/api" :class="{ active: docsActive }">
          <span class="nav-icon deep" aria-hidden="true"><Document /></span>
          <span>接口文档</span>
        </router-link>
        <router-link to="/downloads" :class="{ active: downloadsActive }">
          <span class="nav-icon download" aria-hidden="true"><Download /></span>
          <span>下载中心</span>
        </router-link>
      </nav>
      <div class="nav-actions">
        <router-link v-if="auth.me" class="btn btn-primary btn-sm" to="/console"><Monitor class="btn-icon" aria-hidden="true" />进入控制台</router-link>
        <template v-else>
          <router-link class="nav-login" to="/login">登录</router-link>
          <router-link class="btn btn-primary btn-sm" to="/register">注册账号</router-link>
        </template>
        <button class="mobile-nav-toggle" type="button" :aria-expanded="mobileOpen" aria-controls="site-mobile-nav" :aria-label="mobileOpen ? '关闭导航菜单' : '打开导航菜单'" @click="mobileOpen = !mobileOpen"><i></i><i></i><i></i></button>
      </div>
    </div>
    <nav v-if="mobileOpen" id="site-mobile-nav" class="mobile-panel" aria-label="移动端导航">
      <router-link v-for="item in sections" :key="item.anchor" :to="{ path: '/', hash: item.anchor }" @click="closeMobile">
        <span class="nav-icon" :class="item.tone" aria-hidden="true"><component :is="item.icon" /></span>
        <span>{{ item.label }}</span>
      </router-link>
      <router-link to="/docs/api" :class="{ active: docsActive }" @click="closeMobile">
        <span class="nav-icon deep" aria-hidden="true"><Document /></span>
        <span>接口文档</span>
      </router-link>
      <router-link to="/downloads" :class="{ active: downloadsActive }" @click="closeMobile">
        <span class="nav-icon download" aria-hidden="true"><Download /></span>
        <span>下载中心</span>
      </router-link>
      <router-link v-if="!auth.me" to="/login" @click="closeMobile">登录</router-link>
      <router-link v-else to="/console" @click="closeMobile" class="mobile-console-link"><Monitor class="mobile-console-icon" aria-hidden="true" />进入控制台</router-link>
    </nav>
  </header>
</template>

<style scoped>
.site-nav { position:relative; z-index:20; height:78px; border-bottom:1px solid rgba(30,60,45,.08); background:rgba(245,243,236,.88); backdrop-filter:blur(16px); }
.nav-inner { width:min(1180px,calc(100% - 48px)); height:100%; margin:0 auto; display:flex; align-items:center; justify-content:space-between; }
.desktop-nav { display:flex; align-items:center; gap:4px; margin-left:46px; font-size:13px; color:#48584d; }
.desktop-nav a { position:relative; display:inline-flex; align-items:center; gap:8px; padding:6px 9px 6px 6px; border-radius:10px; transition:color .18s ease, background .18s ease; }
.desktop-nav a:hover { color:var(--green-800); background:rgba(23,102,74,.055); }
.nav-icon { display:grid; place-items:center; width:27px; height:27px; flex:0 0 auto; border:1px solid transparent; border-radius:8px; transition:background .18s ease, color .18s ease, transform .18s ease; }
.nav-icon :deep(svg) { display:block; width:15px; height:15px; }
.nav-icon.sage { background:#e7efe7; color:#2c674d; border-color:rgba(44,103,77,.07); }
.nav-icon.teal { background:#e4efec; color:#2f6a61; border-color:rgba(47,106,97,.07); }
.nav-icon.warm { background:#f3e7d9; color:#9b653f; border-color:rgba(155,101,63,.07); }
.nav-icon.deep { background:#e7ebe4; color:#3e5546; border-color:rgba(62,85,70,.07); }
.nav-icon.download { background:#ece4d6; color:#7a5a3e; border-color:rgba(122,90,62,.08); }
.desktop-nav a:hover .nav-icon { background:var(--green-800); color:#fff; border-color:var(--green-800); transform:translateY(-1px); }
.desktop-nav a.active { color:var(--green-800); font-weight:650; }
.desktop-nav a.active .nav-icon { background:var(--green-800); color:#fff; border-color:var(--green-800); }
.btn-icon { width:15px; height:15px; flex:0 0 auto; }
.nav-actions { display:flex; align-items:center; gap:18px; }
.nav-login { font-size:13px; font-weight:600; color:#415348; }
.mobile-nav-toggle { display:none; width:34px; height:34px; padding:9px 7px; border:1px solid rgba(30,60,45,.14); border-radius:10px; background:rgba(255,255,255,.35); cursor:pointer; flex-direction:column; justify-content:center; gap:4px; }
.mobile-nav-toggle i { display:block; height:1.5px; border-radius:2px; background:#274237; }
.mobile-panel { display:none; }
@media(max-width:960px){
  .desktop-nav{display:none}
  .mobile-nav-toggle{display:flex}
  .nav-inner{position:relative}
  .mobile-panel{display:flex;flex-direction:column;position:absolute;z-index:30;top:100%;left:0;right:0;padding:10px 24px 22px;gap:2px;background:#f4f1e7;border-bottom:1px solid rgba(30,60,45,.12);box-shadow:0 18px 35px rgba(15,37,28,.14)}
  .mobile-panel a{display:flex;align-items:center;gap:11px;padding:10px 2px;color:#354d40;font-size:14px;font-weight:550;border-bottom:1px solid rgba(30,60,45,.07)}
  .mobile-panel a:last-child{border-bottom:0;color:var(--green-700);font-weight:700}
  .mobile-panel a.active{color:var(--green-800);font-weight:650}
  .mobile-panel .nav-icon{width:29px;height:29px;border-radius:9px}
  .mobile-panel .nav-icon :deep(svg){width:16px;height:16px}
  .mobile-console-link{font-weight:700}
  .mobile-console-icon{width:16px;height:16px;flex:0 0 auto}
}
@media(max-width:560px){
  .nav-inner{width:calc(100% - 30px)}
  .nav-login{display:none}
}
</style>
