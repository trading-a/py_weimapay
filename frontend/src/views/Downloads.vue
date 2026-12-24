<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import BrandMark from '../components/BrandMark.vue'
import http from '../api/http'
import { useAuthStore } from '../stores/auth'

interface DownloadItem {
  filename: string
  title: string
  kind: string
  description: string
  version: string
  size: number
  sha256: string
  url: string
}

const auth = useAuthStore()
const items = ref<DownloadItem[]>([])
const loading = ref(true)
const error = ref('')

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(2)} MB`
  return `${Math.round(bytes / 1024)} KB`
}

function assetRole(filename: string): string {
  return ({
    'budpay.apk': '确认到账时必需',
    '屏幕永亮.apk': '可选辅助',
    'demo.zip': '接入参考',
  } as Record<string, string>)[filename] || '接入资料'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    items.value = (await http.get('/downloads') as any).items
  } catch (e) {
    error.value = (e as Error).message || '下载资源暂时无法读取，请稍后重试。'
  } finally {
    loading.value = false
  }
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.warning('浏览器未允许自动复制，请手动选中文本复制')
  }
}

onMounted(async () => {
  document.title = '下载中心 · 微码支付'
  await load()
})
</script>

<template>
  <div class="downloads-page">
    <header class="dl-nav">
      <div class="dl-nav-inner">
        <router-link to="/" class="dl-brand"><BrandMark /><span>微码支付<small>DOWNLOAD CENTER</small></span></router-link>
        <nav class="dl-top-links" aria-label="主导航">
          <router-link to="/">首页</router-link>
          <router-link to="/docs">接入文档</router-link>
          <router-link to="/downloads" class="active">工具下载</router-link>
        </nav>
        <router-link class="btn btn-primary btn-sm" :to="auth.me ? '/console' : '/login'">{{ auth.me ? '进入控制台' : '登录 / 开始接入' }}</router-link>
      </div>
    </header>

    <main>
      <section class="dl-hero">
        <div class="dl-hero-inner">
          <span class="eyebrow">接入工具</span>
          <h1>下载中心</h1>
          <p>这里提供接口接入所需的监控端、挂机辅助工具和 PHP 示例，使用前请先阅读<router-link to="/docs/api">接口文档</router-link>。</p>
          <div class="dl-hero-notes">
            <span><i></i>用于接口到账确认</span>
            <span><i></i>安卓监控端与辅助工具</span>
            <span><i></i>PHP 接入示例</span>
          </div>
        </div>
      </section>

      <section class="dl-section">
        <div class="dl-section-head">
          <div><span class="eyebrow">下载与使用</span><h2>三个文件，各有各的用途。</h2></div>
          <p>确认到账需要 <b>budpay.apk</b>，挂机常亮按需使用 <b>屏幕永亮.apk</b>，PHP 接入示例是 <b>demo.zip</b>。</p>
        </div>

        <div v-if="loading" class="dl-state"><span class="spinner"></span>正在读取下载资源…</div>
        <div v-else-if="error" class="dl-state dl-error">
          <strong>{{ error }}</strong>
          <button class="btn btn-primary btn-sm" type="button" @click="load">重新加载</button>
        </div>
        <div v-else class="dl-grid">
          <article v-for="(item, index) in items" :key="item.filename" class="dl-card">
            <div class="dl-card-top"><span class="dl-no">0{{ index + 1 }}</span><span class="dl-role">{{ assetRole(item.filename) }}</span></div>
            <h2>{{ item.title }}</h2>
            <span class="dl-kind">{{ item.kind }}</span>
            <p class="dl-desc">{{ item.description }}</p>
            <div class="dl-meta">
              <span><small>文件</small><b class="mono">{{ item.filename }}</b></span>
              <span><small>版本</small><b>{{ item.version }}</b></span>
              <span><small>大小</small><b>{{ formatSize(item.size) }}</b></span>
            </div>
            <details class="dl-checksum">
              <summary>文件校验信息（SHA-256）</summary>
              <code>{{ item.sha256 }}</code>
              <button type="button" @click="copy(item.sha256)">复制校验值</button>
            </details>
            <a class="btn btn-primary dl-button" :href="item.url" :download="item.filename">
              下载 {{ item.title }} <span>↓</span>
            </a>
          </article>
        </div>
      </section>

      <section class="dl-guide">
        <div class="dl-guide-inner">
          <div class="dl-guide-copy">
            <span class="eyebrow light">Monitor setup</span>
            <h2>监控端怎么配？<br>扫码或粘贴同一份配置。</h2>
            <p>配置二维码和配置字符串在商户控制台的“应用管理 → 监控端配置”里，仅具备应用管理权限的成员可以查看。</p>
            <div class="dl-guide-actions">
              <router-link class="btn btn-clay" :to="auth.me ? '/console/apps' : '/login'">前往应用管理 <span>↗</span></router-link>
              <router-link class="btn dl-ghost" to="/docs/api">查看接口文档</router-link>
            </div>
          </div>
          <div class="dl-steps">
            <div class="dl-step"><span>01</span><div><b>下载并安装监控端</b><p>在商户专用安卓手机上安装 budpay.apk，并开启通知使用权。</p></div></div>
            <div class="dl-step"><span>02</span><div><b>打开监控端配置</b><p>在商户控制台应用行点击“监控端配置”，得到二维码和配置字符串。</p></div></div>
            <div class="dl-step"><span>03</span><div><b>扫码或手工粘贴</b><p>两种方式都写入同一份配置：服务地址、通信密钥、接入号。</p></div></div>
            <div class="dl-step"><span>04</span><div><b>保持在线，验证上报</b><p>保持联网和系统时间准确。付款后到“到账监控”查看是否确认成功。</p></div></div>
          </div>
        </div>
      </section>

      <section class="dl-note">
        <div class="dl-note-inner">
          <div><span class="dl-note-mark">i</span><div><b>关于“屏幕永亮”</b><p>它是可选的挂机辅助工具，只用于保持手机屏幕或 CPU 唤醒，不参与支付上报和到账确认。演示压缩包是 PHP 接入参考，不是平台的安装程序。</p></div></div>
          <router-link to="/docs/api">阅读完整支付流程 →</router-link>
        </div>
      </section>
    </main>

    <footer class="dl-footer">
      <div class="dl-footer-inner"><span>© 2026 微码支付</span><span>接入工具</span></div>
    </footer>
  </div>
</template>

<style scoped>
.downloads-page { min-height:100vh; background:var(--paper); color:var(--ink); }
.dl-nav { height:74px; background:rgba(247,245,238,.94); border-bottom:1px solid rgba(30,60,45,.1); backdrop-filter:blur(12px); position:sticky; top:0; z-index:30; }
.dl-nav-inner { width:min(1180px,calc(100% - 48px)); height:100%; margin:auto; display:flex; align-items:center; gap:38px; }
.dl-brand { display:flex; align-items:center; gap:10px; color:var(--green-950); font-size:17px; font-weight:700; letter-spacing:-.02em; flex:0 0 auto; }
.dl-brand small { display:block; font-size:8px; letter-spacing:.15em; color:#809184; margin-top:2px; font-weight:650; }
.dl-top-links { display:flex; gap:26px; flex:1; color:#66766b; font-size:12px; }
.dl-top-links a { padding:7px 0; }
.dl-top-links a:hover, .dl-top-links a.active { color:var(--green-800); }
.dl-top-links a.active { font-weight:650; position:relative; }
.dl-top-links a.active::after { content:""; position:absolute; left:0; right:0; bottom:0; height:2px; background:#d79567; border-radius:2px; }
.dl-hero { position:relative; overflow:hidden; background:var(--green-950); color:#f8f3e4; }
.dl-hero::before { content:""; position:absolute; inset:0; background:radial-gradient(circle at 82% 28%, rgba(52,112,86,.6), transparent 34%), linear-gradient(115deg,#0c3027,#103f32 58%,#0b2e25); }
.dl-hero::after { content:""; position:absolute; width:420px; height:420px; right:-150px; top:-220px; border:1px solid rgba(255,255,255,.09); border-radius:50%; box-shadow:0 0 0 55px rgba(255,255,255,.018),0 0 0 110px rgba(255,255,255,.018); }
.dl-hero-inner { position:relative; z-index:1; width:min(1180px,calc(100% - 48px)); margin:auto; padding:75px 0 70px; }
.dl-hero .eyebrow { color:#aac4b2; }
.dl-hero h1 { font-family:var(--serif); font-weight:600; font-size:clamp(48px,6vw,76px); letter-spacing:-.045em; line-height:1.15; margin:17px 0 18px; }
.dl-hero p { max-width:620px; color:#b7c9bd; font-size:15px; line-height:1.9; margin:0; }
.dl-hero p a { color:#f0c69f; text-decoration:underline; text-underline-offset:3px; }
.dl-hero-notes { display:flex; gap:25px; flex-wrap:wrap; margin-top:31px; color:#d8e4d9; font-size:11px; }
.dl-hero-notes span { display:inline-flex; gap:8px; align-items:center; }
.dl-hero-notes i { width:5px; height:5px; border-radius:50%; background:#dfa276; }
.dl-section { width:min(1180px,calc(100% - 48px)); margin:auto; padding:72px 0 80px; }
.dl-section-head { display:flex; justify-content:space-between; align-items:flex-end; gap:50px; margin-bottom:34px; }
.dl-section-head h2 { font-family:var(--serif); font-weight:600; font-size:34px; letter-spacing:-.03em; margin:12px 0 0; }
.dl-section-head p { max-width:400px; color:var(--muted); font-size:12px; line-height:1.9; margin:0 0 4px; }
.dl-section-head b { color:#415b4b; font-weight:650; }
.dl-state { padding:55px 20px; border:1px solid var(--line); border-radius:14px; background:var(--card); color:var(--muted); text-align:center; display:flex; align-items:center; justify-content:center; gap:10px; }
.dl-error { flex-direction:column; }
.spinner { width:20px; height:20px; border:2px solid #dbe1d5; border-top-color:#27745a; border-radius:50%; animation:spin .8s linear infinite; }
@keyframes spin { to { transform:rotate(360deg); } }
.dl-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:15px; align-items:stretch; }
.dl-card { display:flex; flex-direction:column; min-width:0; padding:25px 24px 23px; background:var(--card); border:1px solid var(--line); border-radius:5px 5px 18px 18px; box-shadow:0 12px 35px rgba(35,48,38,.045); }
.dl-card-top { display:flex; justify-content:space-between; align-items:center; gap:10px; }
.dl-no { font-family:Georgia,serif; color:#c1b9a8; font-size:20px; font-style:italic; }
.dl-role { border-radius:99px; padding:5px 9px; background:#e6efe6; color:#2d644d; font-size:10px; font-weight:650; white-space:nowrap; }
.dl-kind { display:inline-block; align-self:flex-start; border-radius:5px; padding:3px 7px; background:#f1e8db; color:#8a6a4b; font-size:10px; white-space:nowrap; }
.dl-card h2 { font-family:var(--serif); font-weight:600; font-size:24px; letter-spacing:-.025em; margin:22px 0 8px; }
.dl-desc { color:var(--muted); font-size:12px; line-height:1.85; margin:0; min-height:68px; }
.dl-meta { display:grid; gap:8px; border-top:1px solid #eeeadd; margin-top:19px; padding-top:15px; }
.dl-meta span { display:flex; justify-content:space-between; align-items:baseline; gap:12px; font-size:11px; color:#6d796f; }
.dl-meta small { color:#939b92; font-size:10px; white-space:nowrap; }
.dl-meta b { color:#344d3d; font-size:11px; font-weight:650; text-align:right; overflow-wrap:anywhere; }
.dl-checksum { margin-top:13px; padding-top:13px; border-top:1px solid #eeeadd; }
.dl-checksum summary { cursor:pointer; color:#6f7d72; font-size:10px; }
.dl-checksum[open] summary { margin-bottom:7px; }
.dl-checksum code { display:block; color:#6f7d72; font-size:9px; line-height:1.55; word-break:break-all; }
.dl-checksum button { border:0; background:transparent; padding:0; margin-top:6px; color:var(--green-700); font-size:10px; cursor:pointer; }
.dl-checksum button:hover { text-decoration:underline; text-underline-offset:3px; }
.dl-button { width:100%; margin-top:19px; border-radius:10px; padding:11px 14px; font-size:12px; }
.dl-button span { margin-left:auto; font-size:15px; }
.dl-guide { background:#e9e5d9; border-top:1px solid #dfdacd; border-bottom:1px solid #dfdacd; padding:66px 0; }
.dl-guide-inner { width:min(1180px,calc(100% - 48px)); margin:auto; display:grid; grid-template-columns:.9fr 1.1fr; gap:70px; align-items:center; }
.eyebrow.light { color:#6b806f; }
.dl-guide h2 { font-family:var(--serif); font-weight:600; font-size:35px; line-height:1.35; letter-spacing:-.03em; margin:13px 0 16px; color:#263e30; }
.dl-guide-copy > p { color:#677268; font-size:13px; line-height:1.9; max-width:390px; }
.dl-guide-actions { display:flex; gap:10px; flex-wrap:wrap; margin-top:23px; }
.dl-ghost { border-color:#c9c8b9; color:#32483a; background:transparent; }
.dl-ghost:hover { background:rgba(255,255,255,.35); }
.dl-steps { display:grid; gap:0; }
.dl-step { display:flex; gap:16px; padding:0 0 21px; position:relative; }
.dl-step:last-child { padding-bottom:0; }
.dl-step > span { font-family:Georgia,serif; font-style:italic; color:#b18a68; font-size:17px; width:31px; flex:0 0 31px; }
.dl-step b { display:block; color:#2e4537; font-size:13px; font-weight:700; margin:1px 0 5px; }
.dl-step p { color:#6e786e; font-size:12px; line-height:1.8; margin:0; }
.dl-step code { background:#ddd9ca; color:#34523f; border-radius:4px; padding:1px 4px; font-size:11px; }
.dl-note { width:min(1180px,calc(100% - 48px)); margin:auto; padding:32px 0 38px; }
.dl-note-inner { display:flex; justify-content:space-between; align-items:center; gap:30px; border:1px solid #dfe0d5; border-radius:12px; background:#f9f8f2; padding:17px 20px; }
.dl-note-inner > div { display:flex; gap:12px; align-items:flex-start; }
.dl-note-mark { display:grid; place-items:center; width:23px; height:23px; border-radius:50%; background:#e6efe6; color:var(--green-700); font-family:Georgia,serif; font-weight:700; flex:0 0 auto; }
.dl-note b { display:block; color:#395241; font-size:12px; margin:2px 0 4px; }
.dl-note p { margin:0; color:#7c887e; font-size:11px; line-height:1.75; }
.dl-note a { color:var(--green-700); font-size:11px; font-weight:650; white-space:nowrap; }
.dl-footer { border-top:1px solid var(--line); background:#ebe8de; }
.dl-footer-inner { width:min(1180px,calc(100% - 48px)); margin:auto; padding:24px 0; display:flex; justify-content:space-between; gap:20px; color:#8c948c; font-size:10px; }
@media(max-width:960px){ .dl-section-head{flex-direction:column;align-items:flex-start;gap:14px}.dl-grid{grid-template-columns:1fr}.dl-desc{min-height:0}.dl-guide-inner{grid-template-columns:1fr;gap:32px}.dl-note-inner{align-items:flex-start;flex-direction:column} }
@media(max-width:700px){ .dl-nav-inner{width:calc(100% - 30px);gap:15px}.dl-top-links{display:none}.dl-nav-inner>.btn{margin-left:auto}.dl-hero-inner,.dl-section,.dl-guide-inner,.dl-note,.dl-footer-inner{width:calc(100% - 30px)}.dl-hero-inner{padding:55px 0 52px}.dl-hero h1{font-size:50px}.dl-section{padding:50px 0 55px}.dl-section-head h2,.dl-guide h2{font-size:29px}.dl-guide{padding:48px 0}.dl-footer-inner{flex-direction:column;gap:6px} }
</style>
