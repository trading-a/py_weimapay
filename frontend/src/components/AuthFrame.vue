<script setup lang="ts">
import BrandMark from './BrandMark.vue'
defineProps<{ eyebrow: string; title: string; subtitle: string }>()
</script>

<template>
  <div class="auth-page">
    <div class="auth-shell">
      <section class="auth-brand">
        <div class="auth-brand-top">
          <router-link to="/" class="brand light"><BrandMark light /><span>微码支付<small>WEIMAPAY</small></span></router-link>
          <router-link to="/" class="back-home">← 返回官网</router-link>
        </div>
        <div class="auth-quote">
          <span class="quote-mark">“</span>
          <p>收款不是系统里一个绿色的点，而是一条清楚、可追溯、值得信任的链路。</p>
          <div class="quote-by"><span>WM</span><div><b>微码支付</b><small>把复杂留给系统，把确定交给商户</small></div></div>
        </div>
        <div class="auth-orbs"></div>
        <div class="auth-brand-foot">安全连接 · 受控权限 · 结果可核验</div>
      </section>
      <section class="auth-form-wrap">
        <div class="auth-form">
          <span class="eyebrow">{{ eyebrow }}</span>
          <h1>{{ title }}</h1>
          <p class="auth-sub">{{ subtitle }}</p>
          <slot />
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.auth-page { min-height:100vh; display:grid; place-items:center; padding:26px; background:#eae7dc; }
.auth-shell { width:min(1040px,100%); min-height:660px; display:grid; grid-template-columns:.87fr 1.13fr; background:var(--card); border:1px solid #dcd9cd; border-radius:26px; box-shadow:0 35px 90px rgba(38,50,38,.12); overflow:hidden; }
.auth-brand { background:var(--green-950); color:#f7f2e3; padding:36px 38px; display:flex; flex-direction:column; justify-content:space-between; position:relative; overflow:hidden; }
.auth-brand::before { content:""; position:absolute; inset:0; background:radial-gradient(circle at 30% 80%,rgba(50,110,83,.55),transparent 40%); }
.auth-brand-top,.auth-quote,.auth-brand-foot { position:relative; z-index:2; }
.brand.light { color:#f8f5eb; }
.brand.light small { color:#b6c8bb; }
.auth-brand-top { display:flex; justify-content:space-between; align-items:center; }
.back-home { font-size:11px; color:#adc2b4; }
.back-home:hover { color:#fff; }
.quote-mark { font-family:Georgia,serif; font-size:76px; line-height:.6; color:#e1a171; display:block; height:43px; }
.auth-quote p { font-family:var(--serif); font-size:30px; line-height:1.5; letter-spacing:-.025em; font-weight:500; margin:0 0 26px; }
.quote-by { display:flex; align-items:center; gap:11px; }
.quote-by > span { width:33px; height:33px; display:grid; place-items:center; border:1px solid rgba(255,255,255,.2); border-radius:50%; font-family:Georgia,serif; font-size:11px; color:#e3ae80; }
.quote-by b { display:block; font-size:11px; font-weight:650; margin-bottom:3px; } .quote-by small { color:#8ca697; font-size:10px; }
.auth-orbs { position:absolute; width:380px; height:380px; border:1px solid rgba(255,255,255,.07); border-radius:50%; right:-190px; bottom:-120px; box-shadow:0 0 0 54px rgba(255,255,255,.018),0 0 0 108px rgba(255,255,255,.018); }
.auth-brand-foot { color:#819b8c; font-size:10px; letter-spacing:.05em; }
.auth-form-wrap { display:flex; align-items:center; justify-content:center; padding:48px 58px; background:linear-gradient(145deg,#fffdf8,#f9f6ed); }
.auth-form { width:100%; max-width:380px; }
.auth-form h1 { font-family:var(--serif); font-size:35px; letter-spacing:-.035em; font-weight:600; margin:13px 0 10px; }
.auth-sub { color:var(--muted); line-height:1.75; font-size:13px; margin-bottom:27px; }
@media(max-width:780px){.auth-shell{grid-template-columns:1fr}.auth-brand{display:none}.auth-form-wrap{padding:38px 28px}.auth-shell{min-height:auto}.auth-page{padding:14px}}
</style>

