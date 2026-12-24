<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import MarkdownIt from 'markdown-it'
import BrandMark from '../components/BrandMark.vue'
import http from '../api/http'
import { useAuthStore } from '../stores/auth'

interface DocItem { slug: string; title: string; summary: string }
interface TocItem { level: number; title: string; id: string }

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const docs = ref<DocItem[]>([])
const current = ref<any>(null)
const html = ref('')
const toc = ref<TocItem[]>([])
const loading = ref(true)
const error = ref('')
const activeHeading = ref('')
let loadSequence = 0
let observer: IntersectionObserver | null = null

const currentIndex = computed(() => docs.value.findIndex((item) => item.slug === current.value?.slug))
const nextDoc = computed(() => {
  if (currentIndex.value < 0 || currentIndex.value >= docs.value.length - 1) return null
  return docs.value[currentIndex.value + 1]
})
const nextAction = computed(() => {
  if (auth.merchant && auth.can('merchant:apps:read')) {
    return { to: '/console/apps', kicker: '准备好接入凭据后', title: '前往应用管理配置接入号、密钥和回调域名 →' }
  }
  if (!auth.me) {
    return { to: '/login', kicker: '还没有登录商户控制台', title: '登录后前往应用管理配置接入凭据 →' }
  }
  return { to: '/console', kicker: '下一步', title: '返回控制台查看当前工作空间 →' }
})
const currentSlug = computed(() => String(route.params.slug || 'legacy-api'))
const markdown = new MarkdownIt({ html: false, linkify: true, breaks: false })

function headingText(inline: any): string {
  const children = inline?.children || []
  const text = children.filter((token: any) => token.type === 'text' || token.type === 'code_inline').map((token: any) => token.content).join('')
  return (text || inline?.content || '').trim()
}

function headingId(title: string, used: Map<string, number>): string {
  const base = title.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-+|-+$/g, '') || 'section'
  const count = (used.get(base) || 0) + 1
  used.set(base, count)
  return count === 1 ? base : `${base}-${count}`
}

function renderMarkdown(source: string) {
  const env = {}
  const rawTokens = markdown.parse(source, env)
  // 文档页顶部已经从同一份 Markdown 提取了标题和摘要，这里不重复展示开头两段。
  const tokens: any[] = []
  let skippedTitle = false
  let skippedSummary = false
  for (let i = 0; i < rawTokens.length; i += 1) {
    const token = rawTokens[i]
    if (!skippedTitle && token.type === 'heading_open' && token.tag === 'h1') {
      skippedTitle = true
      i += 2
      continue
    }
    if (skippedTitle && !skippedSummary && token.type === 'paragraph_open') {
      skippedSummary = true
      i += 2
      continue
    }
    if (!skippedSummary && token.type === 'heading_open') skippedSummary = true
    tokens.push(token)
  }
  const used = new Map<string, number>()
  const items: TocItem[] = []
  for (let i = 0; i < tokens.length; i += 1) {
    const token = tokens[i]
    if (token.type === 'heading_open') {
      const title = headingText(tokens[i + 1])
      const level = Number(token.tag.slice(1))
      if (level === 2 || level === 3) {
        const id = headingId(title, used)
        token.attrSet('id', id)
        items.push({ level, title, id })
      }
    }
    if (token.type === 'link_open') {
      const href = token.attrGet('href') || ''
      if (/^https?:\/\//i.test(href)) {
        token.attrSet('target', '_blank')
        token.attrSet('rel', 'noopener noreferrer')
      } else if (href.endsWith('.md') && !href.startsWith('http')) {
        token.attrSet('href', `/docs/${href.split('/').pop()?.replace(/\.md$/, '') || 'legacy-api'}`)
      }
    }
  }
  html.value = markdown.renderer.render(tokens, markdown.options, env)
  toc.value = items
  observeHeadings()
}

function scrollToHeading(id: string) {
  const element = document.getElementById(id)
  if (!element) return
  activeHeading.value = id
  element.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function observeHeadings() {
  observer?.disconnect()
  observer = null
  if (typeof IntersectionObserver === 'undefined') return
  nextTick(() => {
    const headings = document.querySelectorAll<HTMLElement>('.doc-content h2[id], .doc-content h3[id]')
    if (!headings.length) return
    observer = new IntersectionObserver((entries) => {
      const visible = entries.filter((entry) => entry.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)
      if (visible.length) activeHeading.value = visible[0].target.id
    }, { rootMargin: '-95px 0px -72% 0px', threshold: 0 })
    headings.forEach((heading) => observer?.observe(heading))
    activeHeading.value = headings[0].id
  })
}

async function loadDocsList() {
  try {
    docs.value = (await http.get('/integration-docs') as any).items
  } catch {
    if (!error.value) error.value = '文档目录暂时无法加载，请稍后刷新重试。'
  }
}

async function loadDoc(slug: string) {
  const sequence = ++loadSequence
  loading.value = true
  error.value = ''
  try {
    const result = await http.get(`/integration-docs/${encodeURIComponent(slug)}`) as any
    if (sequence !== loadSequence) return
    current.value = result
    renderMarkdown(result.markdown)
    document.title = `${result.title} · 微码支付接口文档`
    await nextTick()
    if (route.hash) {
      document.getElementById(decodeURIComponent(route.hash.slice(1)))?.scrollIntoView({ block: 'start' })
    } else {
      window.scrollTo({ top: 0 })
    }
  } catch (e: any) {
    if (sequence !== loadSequence) return
    current.value = null
    html.value = ''
    toc.value = []
    error.value = e?.response?.status === 404 ? '没有找到这份接口文档。' : '接口文档加载失败，请检查服务是否可用。'
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

function goDoc(slug: string) {
  if (slug === route.params.slug) return
  router.push(`/docs/${slug}`)
}

onMounted(async () => {
  await loadDocsList()
  if (!['legacy-api', 'api-v1'].includes(currentSlug.value)) {
    await router.replace('/docs/legacy-api')
    return
  }
  await loadDoc(currentSlug.value)
})

watch(() => route.params.slug, (slug) => {
  if (slug && route.name === 'docs') loadDoc(String(slug))
})

onBeforeUnmount(() => {
  observer?.disconnect()
  document.title = '微码支付'
})
</script>

<template>
  <div class="docs-page">
    <header class="docs-nav">
      <div class="docs-nav-inner">
        <router-link to="/" class="docs-brand"><BrandMark /><span>微码支付<small>DEVELOPER DOCS</small></span></router-link>
        <nav class="docs-top-links">
          <router-link to="/">首页</router-link>
          <router-link to="/docs" class="active">接口文档</router-link>
          <router-link to="/downloads">下载中心</router-link>
          <a href="/#flow">接入流程</a>
        </nav>
        <router-link class="btn btn-primary btn-sm" :to="auth.me ? '/console' : '/login'">{{ auth.me ? '进入控制台' : '登录 / 开始接入' }}</router-link>
      </div>
    </header>

    <div class="docs-shell">
      <aside class="docs-side">
        <div class="side-title">
          <span class="eyebrow">Integration guide</span>
          <h1>接口文档</h1>
          <p>先看接入示例，再查字段与签名。文档随代码仓库维护，网站直接读取同一份 Markdown。</p>
        </div>
        <nav class="doc-library" aria-label="接口文档目录">
          <button v-for="(doc, index) in docs" :key="doc.slug" class="doc-pick" :class="{ active: doc.slug === currentSlug }" @click="goDoc(doc.slug)">
            <span class="doc-pick-no">0{{ index + 1 }} / {{ doc.slug }}.md</span>
            <strong>{{ doc.title }}</strong>
            <small>{{ doc.summary }}</small>
          </button>
          <div v-if="!docs.length && loading" class="side-loading">正在读取文档目录…</div>
        </nav>
        <div class="single-source">
          <span class="source-glyph">M↓</span>
          <div><b>单一维护来源</b><small>仓库 docs/ 下的 Markdown<br>网站不另存接口文档副本</small></div>
        </div>
      </aside>

      <main class="doc-main">
        <div v-if="current" class="doc-crumb">
          <div><span>文档</span><b>/</b><span>{{ current.slug }}.md</span></div>
          <a :href="`/api/integration-docs/${current.slug}/raw`" download class="md-download">下载 Markdown <span>↓</span></a>
        </div>
        <div v-if="loading" class="doc-state"><span class="spinner"></span>正在读取文档…</div>
        <div v-else-if="error" class="doc-state error-state"><strong>{{ error }}</strong><p>接口文档可直接从仓库 docs/ 目录维护，保存后刷新即可展示。</p><button class="btn btn-primary btn-sm" @click="loadDoc(currentSlug)">重新加载</button></div>
        <template v-else-if="current">
          <div class="doc-heading">
            <span class="doc-kicker">{{ current.slug === 'api-v1' ? 'NEW INTEGRATION · V1' : 'LEGACY COMPATIBILITY' }}</span>
            <h1>{{ current.title }}</h1>
            <p>{{ current.summary }}</p>
          </div>
          <article class="doc-content" v-html="html"></article>
          <div class="doc-tail">
            <router-link v-if="nextDoc" :to="`/docs/${nextDoc.slug}`" class="next-doc">
              <span>下一篇文档</span><strong>{{ nextDoc.title }} →</strong>
            </router-link>
            <router-link v-else :to="nextAction.to" class="next-doc">
              <span>{{ nextAction.kicker }}</span><strong>{{ nextAction.title }}</strong>
            </router-link>
          </div>
        </template>
      </main>

      <aside class="doc-toc" v-if="toc.length && !loading && !error">
        <span class="toc-title">本页目录</span>
        <button v-for="item in toc" :key="item.id" :class="['toc-item', `level-${item.level}`, { active: activeHeading === item.id }]" @click="scrollToHeading(item.id)">{{ item.title }}</button>
        <div class="toc-tip"><span></span>文档更新后刷新页面即可看到最新内容</div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.docs-page { min-height:100vh; background:#f4f2ea; color:#243a2d; }
.docs-nav { height:74px; background:rgba(247,245,238,.94); border-bottom:1px solid rgba(30,60,45,.1); backdrop-filter:blur(12px); position:sticky; top:0; z-index:30; }
.docs-nav-inner { width:min(1380px,calc(100% - 48px)); height:100%; margin:auto; display:flex; align-items:center; gap:38px; }
.docs-brand { display:flex; align-items:center; gap:10px; color:var(--green-950); font-size:17px; font-weight:700; letter-spacing:-.02em; flex:0 0 auto; }
.docs-brand small { display:block; font-size:8px; letter-spacing:.15em; color:#809184; margin-top:2px; font-weight:650; }
.docs-top-links { display:flex; gap:26px; flex:1; color:#66766b; font-size:12px; }
.docs-top-links a { padding:7px 0; }.docs-top-links a:hover,.docs-top-links a.active { color:var(--green-800); }.docs-top-links a.active { font-weight:650; position:relative; }.docs-top-links a.active::after { content:""; position:absolute; left:0; right:0; bottom:0; height:2px; background:#d79567; border-radius:2px; }
.docs-shell { width:min(1380px,calc(100% - 48px)); margin:0 auto; display:grid; grid-template-columns:242px minmax(0,1fr) 195px; gap:34px; align-items:start; padding:39px 0 70px; }
.docs-side { position:sticky; top:105px; }
.side-title h1 { font-family:var(--serif); font-size:35px; font-weight:600; letter-spacing:-.04em; margin:9px 0 10px; }
.side-title p { color:#7b877e; font-size:11px; line-height:1.9; margin:0 0 24px; }
.doc-library { display:flex; flex-direction:column; gap:8px; }
.doc-pick { display:block; width:100%; text-align:left; border:1px solid transparent; border-radius:12px; padding:13px 13px 14px; background:transparent; cursor:pointer; color:#627168; transition:.16s; }
.doc-pick:hover { background:#faf8f1; border-color:#e5e2d6; }
.doc-pick.active { background:#143c31; border-color:#143c31; color:#f4f0e3; box-shadow:0 11px 25px rgba(20,60,49,.13); }
.doc-pick-no { display:block; font-family:Consolas,monospace; color:#9a9f90; font-size:9px; letter-spacing:.04em; margin-bottom:7px; }
.doc-pick.active .doc-pick-no { color:#95b5a2; }
.doc-pick strong { display:block; font-family:var(--serif); font-size:17px; font-weight:600; line-height:1.4; }
.doc-pick small { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; font-size:10px; line-height:1.7; color:#89968d; margin-top:5px; }
.doc-pick.active small { color:#a9bfb0; }
.side-loading { font-size:11px; color:#89968d; padding:12px; }
.single-source { display:flex; gap:10px; border-top:1px solid #dedcd0; padding-top:18px; margin-top:22px; align-items:flex-start; }
.source-glyph { width:29px; height:32px; display:grid; place-items:center; background:#ece2d1; border-radius:4px 4px 7px 7px; color:#956e4d; font-family:Georgia,serif; font-size:15px; flex:0 0 auto; }
.single-source b { display:block; font-size:10px; color:#455a4d; font-weight:650; margin-bottom:4px; }.single-source small { display:block; color:#8b978e; font-size:9px; line-height:1.65; }
.doc-main { min-width:0; }
.doc-crumb { display:flex; justify-content:space-between; align-items:center; margin-bottom:17px; color:#8e998f; font-size:10px; }.doc-crumb div { display:flex; align-items:center; gap:9px; }.doc-crumb b{color:#c1c5ba;font-weight:400}
.md-download { display:inline-flex; gap:7px; align-items:center; color:#476659; font-size:10px; border:1px solid #d9dacd; border-radius:7px; padding:6px 9px; background:#f9f8f2; }.md-download:hover { color:#1d684f; border-color:#b5c8b7; }
.doc-heading { background:#fffdf7; border:1px solid #e7e3d5; border-bottom:0; border-radius:20px 20px 0 0; padding:32px 48px 28px; }
.doc-kicker { color:#b17d56; font-size:9px; letter-spacing:.14em; font-weight:700; }.doc-heading h1 { font-family:var(--serif); font-size:38px; line-height:1.25; letter-spacing:-.04em; font-weight:600; margin:11px 0 12px; color:#173d30; }
.doc-heading p { color:#748176; line-height:1.85; font-size:12px; margin:0; max-width:720px; }
.doc-content { background:#fffdf7; border:1px solid #e7e3d5; border-radius:0 0 20px 20px; padding:9px 48px 45px; font-size:13px; line-height:1.9; color:#405248; overflow:hidden; }
.doc-content :deep(h1) { display:none; }
.doc-content :deep(h2) { font-family:var(--serif); font-size:25px; line-height:1.4; letter-spacing:-.025em; font-weight:600; color:#193e31; margin:41px 0 16px; padding-top:26px; border-top:1px solid #ece8dc; scroll-margin-top:95px; }
.doc-content :deep(h3) { font-size:15px; font-weight:700; color:#2d5142; margin:28px 0 11px; scroll-margin-top:95px; }
.doc-content :deep(p) { margin:12px 0; }
.doc-content :deep(a) { color:#1c7356; text-decoration:underline; text-decoration-color:#a8c7b3; text-underline-offset:3px; }
.doc-content :deep(strong) { color:#223e30; font-weight:700; }
.doc-content :deep(ul),.doc-content :deep(ol) { padding-left:22px; margin:12px 0 18px; }
.doc-content :deep(li) { margin:5px 0; padding-left:2px; }.doc-content :deep(li::marker) { color:#c18b63; }
.doc-content :deep(code) { font-family:"SFMono-Regular",Consolas,"Liberation Mono",monospace; font-size:.9em; background:#edf0e6; color:#24513f; border:1px solid #e4e9dc; border-radius:5px; padding:1px 5px; }
.doc-content :deep(pre) { background:#102820; color:#d9e8db; border:1px solid #153a2d; border-radius:12px; padding:20px 22px; margin:17px 0 23px; overflow-x:auto; line-height:1.8; font-size:12px; box-shadow:inset 0 1px 0 rgba(255,255,255,.03); }
.doc-content :deep(pre code) { background:transparent; border:0; padding:0; color:inherit; font-size:inherit; white-space:pre; }
.doc-content :deep(table) { display:block; overflow-x:auto; width:max-content; min-width:100%; border-collapse:collapse; margin:16px 0 23px; font-size:12px; line-height:1.75; }
.doc-content :deep(th) { text-align:left; background:#f3f1e7; color:#3c5345; font-weight:700; padding:10px 12px; border-bottom:1px solid #deddd0; white-space:nowrap; }
.doc-content :deep(td) { padding:10px 12px; border-bottom:1px solid #ece9dd; vertical-align:top; color:#536359; }
.doc-content :deep(td code) { white-space:nowrap; font-size:11px; }
.doc-content :deep(blockquote) { margin:17px 0; padding:12px 16px; border-left:3px solid #d49a6c; background:#faf3e8; color:#75604e; border-radius:0 8px 8px 0; }
.doc-content :deep(blockquote p) { margin:0; }
.doc-content :deep(hr) { border:0; border-top:1px solid #ebe7da; margin:30px 0; }
.doc-tail { margin-top:16px; }
.next-doc { display:block; background:#143c31; color:#eef3e8; border-radius:12px; padding:17px 20px; transition:.18s; }.next-doc:hover { transform:translateY(-2px); box-shadow:0 12px 27px rgba(23,54,41,.15); }
.next-doc span { display:block; color:#94b29f; font-size:9px; letter-spacing:.08em; margin-bottom:5px; }.next-doc strong { font-family:var(--serif); font-size:18px; font-weight:600; }
.doc-toc { position:sticky; top:105px; max-height:calc(100vh - 130px); overflow-y:auto; padding-top:6px; }
.toc-title { display:block; color:#8d9a90; font-size:9px; letter-spacing:.14em; font-weight:700; margin-bottom:12px; }
.toc-item { display:block; width:100%; border:0; border-left:1px solid #dddcd0; background:transparent; text-align:left; color:#7b887e; font-size:11px; line-height:1.6; padding:7px 0 7px 13px; cursor:pointer; transition:.15s; }
.toc-item:hover { color:#236951; border-left-color:#97b8a2; }.toc-item.level-3 { padding-left:24px; font-size:10px; }.toc-item.active { color:#195d45; border-left:2px solid #24664f; font-weight:650; margin-left:-1px; }
.toc-tip { display:flex; gap:7px; color:#9ca398; font-size:9px; line-height:1.65; border-top:1px solid #deddd1; padding-top:13px; margin-top:19px; }.toc-tip span { width:5px; height:5px; border-radius:50%; background:#ca9a72; margin-top:4px; flex:0 0 auto; }
.doc-state { background:#fffdf7; border:1px solid #e7e3d5; border-radius:18px; padding:58px 30px; text-align:center; color:#79877c; font-size:12px; display:flex; flex-direction:column; align-items:center; gap:11px; }
.doc-state.error-state strong { color:#4a4236; font-family:var(--serif); font-size:21px; font-weight:600; }.doc-state.error-state p { margin:0; font-size:11px; }
.spinner { width:22px; height:22px; border:2px solid #dbe1d5; border-top-color:#27745a; border-radius:50%; animation:spin .8s linear infinite; }
@keyframes spin { to { transform:rotate(360deg); } }
@media(max-width:1120px){.docs-shell{grid-template-columns:220px minmax(0,1fr);}.doc-toc{display:none}.doc-heading{padding-left:34px;padding-right:34px}.doc-content{padding-left:34px;padding-right:34px}}
@media(max-width:800px){
  .docs-nav-inner{width:calc(100% - 30px);gap:15px}.docs-top-links{display:none}.docs-nav-inner>.btn{margin-left:auto}
  .docs-shell{display:block;width:calc(100% - 30px);padding-top:24px}.docs-side{position:static;margin-bottom:24px}
  .side-title p{margin-bottom:17px}.doc-library{flex-direction:row;overflow-x:auto;padding-bottom:5px}.doc-pick{flex:0 0 218px}.doc-pick small{display:none}.single-source{display:none}
  .doc-heading{padding:24px 22px 21px}.doc-heading h1{font-size:30px}.doc-content{padding:7px 22px 31px}.doc-content :deep(h2){font-size:22px;margin-top:32px}.doc-content :deep(pre){padding:16px 15px;font-size:11px}
}
</style>
