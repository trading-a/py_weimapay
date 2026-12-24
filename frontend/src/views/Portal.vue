<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useAuthStore } from '../stores/auth'
import http from '../api/http'
import BrandMark from '../components/BrandMark.vue'

const auth = useAuthStore()
const site = ref<any>({ name: '微码支付', tagline: '稳定、清晰、可持续的支付接入服务', contact: '', channels: [] })
const docs = ref<any[]>([])
const consoleTarget = computed(() => (auth.me ? '/console' : '/login'))
onMounted(async () => {
  try { site.value = await http.get('/site') } catch { /* portal still renders */ }
  try { docs.value = (await http.get('/integration-docs') as any).items } catch { /* docs links are fetched from the single Markdown source */ }
})

const features = [
  { no: '01', title: '一个网关，两套接口', text: '兼容现有商户的旧版调用，同时提供新接入使用的签名接口和托管收银台。切换平台只需要调整网关地址和运营配置。', tag: 'Legacy + V1' },
  { no: '02', title: '把支付结果说清楚', text: '只有渠道正式结果才能确认收款，超时继续查询、迟到成功仍然入账。每次状态变化都有迹可循，不把“跳回页面”当作付款成功。', tag: '可信确认' },
  { no: '03', title: '控制台就是日常工作面', text: '从商户审核、应用凭据到支付单、退款、通知和经营数据，都在一个控制台里完成。角色决定看到的范围，分工清楚。', tag: '统一控制台' },
]
const steps = [
  { no: '1', title: '注册并提交商户', text: '创建账号，填写最基本的经营与联系人信息，平台审核后启用正式收款。' },
  { no: '2', title: '配置应用与收款方式', text: '生成接入凭据、登记回调域名。已有商户可登记原接入号与通信密钥，保留原接口。' },
  { no: '3', title: '接入、收款和查看', text: '创建支付单，将收银台地址交给顾客；付款结果异步通知，支付和统计同步进入控制台。' },
]
</script>

<template>
  <div class="portal">
    <header class="portal-nav">
      <div class="nav-inner">
        <router-link to="/" class="brand"><BrandMark /><span>{{ site.name }}<small>WEIMAPAY</small></span></router-link>
        <nav class="desktop-nav">
          <a href="#capabilities">产品能力</a>
          <a href="#flow">接入流程</a>
          <a href="#pricing">服务与费率</a>
          <router-link to="/docs">接口文档</router-link>
          <router-link to="/downloads">下载中心</router-link>
          <a href="#developer">开发者</a>
        </nav>
        <div class="nav-actions">
          <router-link v-if="auth.me" class="btn btn-primary btn-sm" to="/console">进入控制台</router-link>
          <template v-else>
            <router-link class="nav-login" to="/login">登录</router-link>
            <router-link class="btn btn-primary btn-sm" to="/register">免费开始</router-link>
          </template>
        </div>
      </div>
    </header>

    <main>
      <section class="hero">
        <div class="hero-inner">
          <div class="hero-copy">
            <div class="hero-pill"><span></span>面向成长型商户的支付运营平台</div>
            <h1>把每一笔收款，<br>接得<span>简单稳妥。</span></h1>
            <p class="hero-lead">{{ site.tagline }}。用清晰的接口连接你的业务，用统一的控制台掌握订单、退款与经营数据。</p>
            <div class="hero-actions">
              <router-link class="btn btn-clay" :to="consoleTarget">开始接入 <span>↗</span></router-link>
              <router-link class="btn hero-secondary" to="/docs/legacy-api">查看接口文档与示例</router-link>
            </div>
            <div class="hero-trust">
              <div><b>旧接口兼容</b><small>现有商户改地址即可切换</small></div>
              <div><b>多数据库</b><small>SQLite · MySQL · PostgreSQL</small></div>
              <div><b>独立部署</b><small>网关不依赖管理端运行</small></div>
            </div>
          </div>
          <div class="hero-art" aria-hidden="true">
            <div class="hero-grid"></div>
            <div class="receipt-card">
              <div class="receipt-top"><span class="receipt-brand"><BrandMark />支付回执</span><span class="paid-dot">已支付</span></div>
              <div class="receipt-amount"><small>本次收款</small><strong>¥ 1,299.00</strong></div>
              <div class="receipt-rows">
                <div><span>商户订单</span><b>WM-2026-0128</b></div>
                <div><span>支付方式</span><b>渠道直连</b></div>
                <div><span>入账状态</span><b class="green">结果已确认</b></div>
              </div>
              <div class="receipt-code"><i v-for="n in 28" :key="n" :style="{ height: 8 + ((n * 7) % 21) + 'px', opacity: .45 + ((n * 3) % 5) / 10 }"></i></div>
              <div class="receipt-edge"></div>
            </div>
            <div class="float-card float-a"><span class="float-icon">✓</span><div><b>回调送达</b><small>2 秒前 · 已自动重试保护</small></div></div>
            <div class="float-card float-b"><span class="float-icon alt">↗</span><div><b>今日收款</b><small>较昨日更稳健地增长</small></div></div>
            <div class="hero-orbit orbit-one"></div><div class="hero-orbit orbit-two"></div>
          </div>
        </div>
      </section>

      <section class="channels-strip">
        <div class="strip-inner">
          <span class="strip-label">收银台支持的方式</span>
          <div class="channel-badges">
            <div v-for="c in site.channels" :key="c.code"><i>{{ c.code.startsWith('wechat') ? '微' : '支' }}</i>{{ c.display_name }}</div>
            <div class="more">以及商户已开通的正式渠道</div>
          </div>
        </div>
      </section>

      <section class="section capabilities" id="capabilities">
        <div class="section-head">
          <div><span class="eyebrow">Built for the long run</span><h2>支付这件事，<br>清楚比花哨更重要。</h2></div>
          <p>从一笔支付的状态判断，到一位运营同事的操作边界，我们把关键规则放在系统里，而不是留在口头说明和临时脚本里。</p>
        </div>
        <div class="feature-grid">
          <article v-for="item in features" :key="item.no" class="feature-card">
            <div class="feature-top"><span>{{ item.no }}</span><em>{{ item.tag }}</em></div>
            <h3>{{ item.title }}</h3><p>{{ item.text }}</p>
            <div class="feature-line"></div>
          </article>
        </div>
      </section>

      <section class="section flow" id="flow">
        <div class="flow-wrap">
          <div class="flow-intro">
            <span class="eyebrow light">From onboarding to collecting</span>
            <h2>从提交资料到完成收款，<br>只需要三步。</h2>
            <p>平台把复杂的部分留在后台，你的团队只需要关注商户、应用和每一笔订单。</p>
            <router-link to="/register" class="link light-link">现在就创建账号 →</router-link>
          </div>
          <div class="flow-steps">
            <div v-for="(step, i) in steps" :key="step.no" class="flow-step">
              <div class="step-no">{{ step.no }}</div>
              <div><h3>{{ step.title }}</h3><p>{{ step.text }}</p></div>
              <div v-if="i < steps.length - 1" class="step-connector"></div>
            </div>
          </div>
        </div>
      </section>

      <section class="section pricing" id="pricing">
        <div class="pricing-text">
          <span class="eyebrow">Simple commercials</span>
          <h2>费用看得见，<br>合作才能走得远。</h2>
          <p>测试环境用于联调和演示，不产生真实扣款。正式服务按成功收款计费，具体执行费率和结算安排以渠道审核及双方约定为准，不在页面里用一个模糊的“低至”做承诺。</p>
          <ul class="tick-list">
            <li><span>✓</span>没有隐藏的接入费或年费</li>
            <li><span>✓</span>只有成功收款才产生渠道费用</li>
            <li><span>✓</span>退款与费用在控制台逐笔可查</li>
          </ul>
        </div>
        <div class="price-card">
          <div class="price-top"><span>标准接入</span><em>测试免费</em></div>
          <div class="price-main"><b>按成功收款</b><small>计费</small></div>
          <p>费率根据签约渠道和业务类型确定，审核通过后在控制台明确展示。</p>
          <div class="price-divider"></div>
          <div class="price-rows"><span>托管收银台 <b>包含</b></span><span>旧版接口兼容 <b>包含</b></span><span>统一控制台 <b>包含</b></span><span>正式收款 <b>审核后开启</b></span></div>
          <router-link to="/register" class="btn btn-light btn-block">提交商户申请</router-link>
        </div>
      </section>

      <section class="developer-band" id="developer">
        <div class="dev-inner">
          <div>
            <span class="eyebrow">Developer notes</span>
            <h2>旧代码不必重写，<br>接口先对齐再上线。</h2>
            <p>新平台保留旧商户熟悉的创建、查询和回调参数。接口说明和可运行的接入示例直接放在网站上，与仓库中的 Markdown 文档保持同一份。</p>
          </div>
          <div class="dev-docs">
            <div class="dev-docs-top"><span>docs/ · Markdown</span><em>单一维护来源</em></div>
            <div v-if="docs.length" class="dev-doc-list">
              <router-link v-for="(doc, i) in docs" :key="doc.slug" :to="`/docs/${doc.slug}`" class="dev-doc">
                <span class="dev-doc-no">0{{ i + 1 }}</span>
                <div class="dev-doc-copy"><small>{{ doc.slug }}.md</small><h3>{{ doc.title }}</h3><p>{{ doc.summary }}</p></div>
                <span class="dev-doc-arrow">↗</span>
              </router-link>
            </div>
            <div v-else class="dev-docs-loading">正在从仓库读取接口文档…</div>
            <div class="dev-docs-foot"><span>网站直接读取仓库同一份文档，不再维护第二份副本</span><router-link to="/docs">打开开发者文档 →</router-link></div>
          </div>
        </div>
      </section>
    </main>

    <footer class="portal-footer">
      <div class="footer-inner">
        <div class="footer-brand"><router-link to="/" class="brand"><BrandMark /><span>{{ site.name }}</span></router-link><p>为认真经营的人，提供清楚、稳妥的支付接入体验。</p></div>
        <div class="footer-links"><a href="#capabilities">产品能力</a><a href="#flow">接入流程</a><router-link to="/docs">接口文档</router-link><router-link to="/downloads">下载中心</router-link><router-link to="/console">控制台</router-link><a :href="'mailto:' + site.contact">{{ site.contact || '联系我们' }}</a></div>
        <div class="footer-meta">© 2026 {{ site.name }} · 以正式签约渠道服务为准</div>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.portal { overflow:hidden; background:var(--paper); }
.portal-nav { position:relative; z-index:20; height:78px; border-bottom:1px solid rgba(30,60,45,.08); background:rgba(245,243,236,.88); backdrop-filter:blur(16px); }
.nav-inner { width:min(1180px,calc(100% - 48px)); height:100%; margin:0 auto; display:flex; align-items:center; justify-content:space-between; }
.desktop-nav { display:flex; gap:34px; margin-left:70px; font-size:13px; color:#48584d; }
.desktop-nav a { position:relative; padding:6px 0; }
.desktop-nav a:hover { color:var(--green-800); }
.nav-actions { display:flex; align-items:center; gap:18px; }
.nav-login { font-size:13px; font-weight:600; color:#415348; }
.hero { position:relative; background:var(--green-950); color:#f8f3e4; min-height:670px; overflow:hidden; }
.hero::before { content:""; position:absolute; inset:0; background:radial-gradient(circle at 72% 38%, rgba(52,112,86,.55), transparent 37%), linear-gradient(115deg, #0c3027 0%, #103f32 55%, #0b2e25 100%); }
.hero-inner { position:relative; width:min(1180px,calc(100% - 48px)); margin:0 auto; display:grid; grid-template-columns:1.04fr .96fr; gap:40px; padding:86px 0 94px; align-items:center; }
.hero-pill { display:inline-flex; align-items:center; gap:9px; padding:7px 13px; border:1px solid rgba(225,239,225,.18); background:rgba(255,255,255,.045); border-radius:999px; color:#bcd0c1; font-size:11px; letter-spacing:.03em; margin-bottom:27px; }
.hero-pill span { width:6px; height:6px; border-radius:50%; background:#e0a06e; box-shadow:0 0 0 4px rgba(224,160,110,.12); }
.hero h1 { font-family:var(--serif); font-size:clamp(44px,5.2vw,72px); line-height:1.15; font-weight:600; letter-spacing:-.045em; margin-bottom:24px; }
.hero h1 span { color:#e3a475; position:relative; }
.hero-lead { max-width:540px; font-size:16px; line-height:1.9; color:#b7c9bd; margin-bottom:32px; }
.hero-actions { display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
.hero-actions .btn { padding:13px 22px; border-radius:12px; }
.hero-secondary { color:#e4ecdf; border-color:rgba(255,255,255,.2); background:rgba(255,255,255,.02); }
.hero-secondary:hover { background:rgba(255,255,255,.08); }
.hero-trust { display:flex; gap:32px; margin-top:52px; }
.hero-trust div { border-left:1px solid rgba(255,255,255,.16); padding-left:14px; }
.hero-trust b { display:block; font-weight:650; font-size:12px; color:#e6ecdf; margin-bottom:5px; }
.hero-trust small { color:#829c8c; font-size:10px; }
.hero-art { position:relative; height:480px; }
.hero-grid { position:absolute; inset:-60px; opacity:.08; background-image:linear-gradient(rgba(255,255,255,.5) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.5) 1px,transparent 1px); background-size:48px 48px; transform:rotate(-8deg); mask-image:radial-gradient(circle at 60% 50%,#000 10%,transparent 65%); }
.receipt-card { position:absolute; z-index:3; width:320px; top:52px; left:110px; transform:rotate(3.5deg); background:#fbf8ec; color:#1d2c23; border-radius:6px 6px 16px 16px; padding:25px 24px 28px; box-shadow:0 34px 80px rgba(0,0,0,.32); }
.receipt-card::before { content:""; position:absolute; inset:8px; border:1px dashed #d1ccbc; border-radius:3px 3px 11px 11px; pointer-events:none; }
.receipt-top,.receipt-rows div,.receipt-amount { position:relative; z-index:1; }
.receipt-top { display:flex; justify-content:space-between; align-items:center; font-size:11px; color:#68756b; }
.receipt-brand { display:flex; gap:7px; align-items:center; font-weight:600; color:#274236; }
.receipt-brand :deep(.brand-mark) { width:23px; height:23px; border-radius:7px; }
.receipt-brand :deep(.brand-mark svg) { width:17px; height:17px; }
.paid-dot { color:#21674b; background:#e6f0e5; padding:4px 7px; border-radius:99px; font-size:9px; font-weight:700; }
.receipt-amount { padding:29px 0 25px; border-bottom:1px dashed #c9c6b6; }
.receipt-amount small { display:block; color:#7e867d; font-size:11px; margin-bottom:7px; }
.receipt-amount strong { font-family:Georgia,"Times New Roman",serif; font-size:40px; letter-spacing:-.03em; font-weight:500; color:#173a2c; }
.receipt-rows { padding-top:18px; display:grid; gap:12px; font-size:11px; }
.receipt-rows div { display:flex; justify-content:space-between; }
.receipt-rows span { color:#7e877f; } .receipt-rows b { font-weight:600; } .receipt-rows .green { color:#1e7654; }
.receipt-code { display:flex; gap:2px; align-items:flex-end; height:33px; margin-top:25px; overflow:hidden; opacity:.68; }
.receipt-code i { display:block; width:2px; background:#1c4737; flex:1; }
.receipt-edge { height:8px; margin:20px -24px -28px; background:radial-gradient(circle, var(--green-950) 4px, transparent 4.5px) 0 0/13px 9px repeat-x; }
.float-card { position:absolute; z-index:5; display:flex; align-items:center; gap:11px; padding:12px 14px; background:rgba(250,247,238,.96); color:#1e3128; border-radius:13px; box-shadow:0 18px 44px rgba(0,0,0,.25); }
.float-a { top:50px; right:-8px; animation:float 6s ease-in-out infinite; }
.float-b { bottom:50px; left:20px; animation:float 7s ease-in-out -2s infinite; }
.float-icon { display:grid; place-items:center; width:31px; height:31px; border-radius:9px; background:#e0eee1; color:#1d694e; font-weight:700; }
.float-icon.alt { background:#f2e2d2; color:#9b562c; }
.float-card b { display:block; font-size:11px; font-weight:700; } .float-card small { display:block; color:#7a857d; font-size:9px; margin-top:3px; }
.hero-orbit { position:absolute; border-radius:50%; border:1px solid rgba(222,236,221,.11); pointer-events:none; }
.orbit-one { width:530px; height:530px; top:-6px; left:14px; } .orbit-two { width:390px; height:390px; top:68px; left:85px; }
@keyframes float { 0%,100%{ transform:translateY(0) rotate(var(--r,0deg)); } 50%{ transform:translateY(-9px) rotate(var(--r,0deg)); } }
.channels-strip { border-bottom:1px solid var(--line); background:#f0eee5; }
.strip-inner { width:min(1180px,calc(100% - 48px)); margin:auto; min-height:86px; display:flex; align-items:center; gap:32px; }
.strip-label { color:#7e897f; font-size:11px; font-weight:600; letter-spacing:.08em; text-transform:uppercase; white-space:nowrap; }
.channel-badges { display:flex; align-items:center; gap:27px; flex-wrap:wrap; }
.channel-badges div { display:flex; align-items:center; gap:8px; font-size:13px; font-weight:650; color:#374b3d; }
.channel-badges i { width:27px; height:27px; display:grid; place-items:center; border-radius:8px; background:#e2eae2; color:#1e674e; font-size:11px; font-style:normal; }
.channel-badges .more { color:#8b958c; font-weight:400; font-size:11px; }
.section { width:min(1180px,calc(100% - 48px)); margin:auto; padding:108px 0; }
.section-head { display:flex; justify-content:space-between; gap:60px; align-items:flex-end; margin-bottom:46px; }
.section h2 { font-family:var(--serif); font-weight:600; font-size:clamp(32px,3.6vw,46px); line-height:1.32; letter-spacing:-.035em; margin:13px 0 0; }
.section-head > p { max-width:410px; margin:0 0 5px; color:var(--muted); line-height:1.95; font-size:14px; }
.feature-grid { display:grid; grid-template-columns:repeat(3,1fr); gap:15px; }
.feature-card { position:relative; background:var(--card); border:1px solid var(--line); border-radius:5px 5px 18px 18px; padding:26px 26px 34px; min-height:300px; overflow:hidden; transition:transform .25s ease, box-shadow .25s ease; }
.feature-card:hover { transform:translateY(-5px); box-shadow:var(--shadow); }
.feature-top { display:flex; justify-content:space-between; align-items:center; margin-bottom:51px; }
.feature-top span { font-family:Georgia,serif; font-size:22px; color:#c6c6b8; font-style:italic; }
.feature-top em { font-style:normal; font-size:10px; color:#8a6a4b; background:#f1e8db; padding:5px 8px; border-radius:6px; }
.feature-card h3 { font-family:var(--serif); font-size:21px; font-weight:600; letter-spacing:-.02em; margin-bottom:13px; }
.feature-card p { color:var(--muted); line-height:1.9; font-size:13px; margin:0; }
.feature-line { position:absolute; bottom:0; left:26px; right:26px; height:2px; background:linear-gradient(90deg,var(--green-700),transparent); opacity:.4; }
.flow { padding-top:0; }
.flow-wrap { background:var(--green-900); color:#f7f2e5; border-radius:6px 6px 26px 26px; padding:64px 58px; display:grid; grid-template-columns:.9fr 1.1fr; gap:70px; overflow:hidden; position:relative; }
.flow-wrap::after { content:""; position:absolute; width:360px; height:360px; right:-170px; top:-180px; border:1px solid rgba(255,255,255,.08); border-radius:50%; box-shadow:0 0 0 50px rgba(255,255,255,.018),0 0 0 100px rgba(255,255,255,.018); }
.eyebrow.light { color:#9bb6a5; }
.flow h2 { font-size:35px; color:#faf6e9; margin-bottom:18px; }
.flow-intro p { color:#a9c0b1; line-height:1.9; max-width:350px; }
.light-link { color:#e6b185; display:inline-block; margin-top:12px; }
.flow-steps { display:flex; flex-direction:column; gap:0; position:relative; z-index:1; }
.flow-step { display:flex; gap:19px; padding:0 0 31px; position:relative; }
.flow-step:last-child { padding-bottom:0; }
.step-no { flex:0 0 34px; width:34px; height:34px; display:grid; place-items:center; border:1px solid rgba(224,236,224,.28); border-radius:50%; font-family:Georgia,serif; font-size:15px; color:#e6b185; }
.flow-step h3 { font-size:14px; font-weight:650; margin:5px 0 7px; color:#f5f2e4; }
.flow-step p { color:#9bb3a3; font-size:12px; line-height:1.8; margin:0; max-width:360px; }
.step-connector { position:absolute; left:17px; top:38px; bottom:5px; width:1px; background:rgba(255,255,255,.12); }
.pricing { display:grid; grid-template-columns:1fr .67fr; gap:100px; align-items:center; }
.pricing-text h2 { margin-bottom:24px; }
.pricing-text > p { color:var(--muted); line-height:1.95; max-width:530px; }
.tick-list { list-style:none; padding:0; margin:31px 0 0; display:grid; gap:14px; }
.tick-list li { display:flex; align-items:center; gap:11px; font-size:13px; color:#47594d; }
.tick-list span { display:grid; place-items:center; width:21px; height:21px; border-radius:50%; background:var(--green-100); color:var(--green-700); font-size:11px; font-weight:700; }
.price-card { background:#e9dfd1; border-radius:6px 6px 22px 22px; padding:30px; color:#312c23; transform:rotate(1.4deg); box-shadow:0 25px 55px rgba(59,47,31,.12); }
.price-top { display:flex; justify-content:space-between; align-items:center; font-size:12px; font-weight:650; }
.price-top em { font-style:normal; font-size:10px; padding:5px 8px; border-radius:99px; background:#f6f0e5; color:#536b56; }
.price-main { display:flex; align-items:baseline; gap:8px; margin-top:28px; }
.price-main b { font-family:var(--serif); font-size:31px; font-weight:600; } .price-main small { color:#796f61; font-size:12px; }
.price-card p { color:#796f61; font-size:12px; line-height:1.8; margin-top:8px; }
.price-divider { height:1px; background:rgba(80,64,44,.12); margin:22px 0; }
.price-rows { display:grid; gap:12px; font-size:12px; margin-bottom:25px; color:#615747; }
.price-rows span { display:flex; justify-content:space-between; } .price-rows b { font-weight:600; color:#2c4432; }
.price-card .btn-light { background:var(--green-900); color:#fff; }
.developer-band { background:#e9e5d9; border-top:1px solid #dfdacd; padding:88px 0; }
.dev-inner { width:min(1180px,calc(100% - 48px)); margin:auto; display:grid; grid-template-columns:1fr 1.1fr; gap:85px; align-items:center; }
.dev-inner h2 { font-family:var(--serif); font-size:38px; line-height:1.35; letter-spacing:-.035em; font-weight:600; margin:13px 0 18px; }
.dev-inner p { color:#697268; line-height:1.9; max-width:400px; }
.dev-docs { background:#fffdf7; border:1px solid #dedacd; border-radius:8px 8px 18px 18px; box-shadow:0 24px 55px rgba(30,43,34,.12); overflow:hidden; }
.dev-docs-top { display:flex; justify-content:space-between; align-items:center; padding:14px 20px; background:#14382d; color:#aac1b1; font-family:"SFMono-Regular",Consolas,monospace; font-size:10px; letter-spacing:.02em; }
.dev-docs-top em { font-style:normal; color:#deb08b; background:rgba(224,166,118,.12); padding:4px 8px; border-radius:99px; font-family:var(--sans); font-size:9px; }
.dev-doc-list { padding:5px 12px; }
.dev-doc { display:flex; gap:15px; align-items:flex-start; padding:19px 8px; border-bottom:1px solid #ece8dc; color:#2e4437; transition:.16s; }
.dev-doc:last-child { border-bottom:0; }.dev-doc:hover { padding-left:13px; padding-right:3px; background:#faf6eb; }
.dev-doc-no { font-family:Georgia,serif; font-style:italic; color:#c5b9a7; font-size:18px; margin-top:2px; flex:0 0 auto; }
.dev-doc-copy { flex:1; min-width:0; }.dev-doc-copy small { display:block; color:#a08c75; font-family:Consolas,monospace; font-size:9px; letter-spacing:.02em; margin-bottom:4px; }
.dev-doc-copy h3 { font-family:var(--serif); font-size:20px; line-height:1.35; font-weight:600; letter-spacing:-.02em; margin:0 0 6px; }
.dev-doc-copy p { font-family:var(--sans); font-size:11px; line-height:1.8; color:#7a857b; margin:0; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
.dev-doc-arrow { color:#b7835c; font-size:17px; margin-top:2px; }
.dev-docs-loading { padding:45px 20px; text-align:center; color:#88948a; font-size:11px; }
.dev-docs-foot { display:flex; justify-content:space-between; gap:14px; align-items:center; background:#f5f1e5; border-top:1px solid #e5dfd0; padding:12px 20px; color:#8a9388; font-size:9px; }.dev-docs-foot a { color:#346d55; font-weight:650; white-space:nowrap; }
.portal-footer { padding:45px 0 24px; background:#ebe8de; border-top:1px solid var(--line); }
.footer-inner { width:min(1180px,calc(100% - 48px)); margin:auto; display:flex; align-items:flex-start; justify-content:space-between; gap:40px; flex-wrap:wrap; }
.footer-brand p { color:#7d877f; font-size:12px; max-width:300px; margin:13px 0 0; line-height:1.7; }
.footer-links { display:flex; gap:24px; color:#59655d; font-size:12px; padding-top:6px; }
.footer-links a:hover { color:var(--green-700); }
.footer-meta { width:100%; padding-top:30px; color:#90968f; font-size:10px; border-top:1px solid #ddd9ce; margin-top:12px; }
@media(max-width:960px){
  .desktop-nav{display:none}.hero-inner{grid-template-columns:1fr;padding-top:60px}.hero-art{display:none}.hero{min-height:0}.footer-inner{gap:24px}
  .section{padding:75px 0}.section-head{flex-direction:column;align-items:flex-start;gap:20px}.feature-grid{grid-template-columns:1fr}.feature-card{min-height:220px}.feature-top{margin-bottom:28px}
  .flow-wrap{grid-template-columns:1fr;gap:40px;padding:40px 30px}.pricing{grid-template-columns:1fr;gap:45px}.dev-inner{grid-template-columns:1fr;gap:35px}.channels-strip{padding:18px 0}.strip-inner{align-items:flex-start;flex-direction:column;gap:14px}
  .hero-trust{gap:17px;flex-wrap:wrap;flex-direction:column;margin-top:35px}.hero-trust div{display:flex;gap:10px;align-items:center}.hero-trust b{margin:0}
}
@media(max-width:560px){.nav-inner,.hero-inner,.section,.dev-inner,.footer-inner,.strip-inner{width:calc(100% - 30px)}.nav-login{display:none}.hero-inner{padding:47px 0 56px}.hero h1{font-size:42px}.flow-wrap{padding:32px 22px}.price-card{transform:none}.dev-docs-foot{flex-direction:column;align-items:flex-start}.section h2{font-size:33px}.footer-links{flex-wrap:wrap}}
</style>
