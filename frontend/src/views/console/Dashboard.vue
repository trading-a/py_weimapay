<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { useAuthStore } from '../../stores/auth'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { channelName, dt, merchantStatus, money, paymentStatus, statusClass } from '../../utils/format'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const data = ref<any>(null)
const loading = ref(true)
const showCreate = ref(route.query.new === '1')
const creating = ref(false)
const createForm = reactive({ name: '', contact_name: '', contact_email: '', contact_phone: '', remark: '' })

const merchant = computed(() => data.value?.merchant || auth.merchant)
const maxDaily = computed(() => Math.max(1, ...(data.value?.daily || []).map((d: any) => Math.max(d.paid_amount, d.refund_amount))))
const chartTotal = computed(() => (data.value?.daily || []).reduce((sum: number, d: any) => sum + d.paid_amount, 0))
const averageTicket = computed(() => {
  const t = data.value?.totals
  return t?.paid_count ? Math.round(t.paid_amount / t.paid_count) : 0
})

async function load() {
  loading.value = true
  try { data.value = await http.get('/console/summary', { params: scope.scopeParams }) } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}

async function createMerchant() {
  if (!createForm.name.trim()) { ElMessage.warning('请填写商户名称'); return }
  creating.value = true
  try {
    await http.post('/console/merchants', createForm)
    await auth.fetchMe()
    ElMessage.success('商户申请已创建，等待平台审核')
    showCreate.value = false
    createForm.name = ''
    await router.replace('/console')
    await load()
  } catch (e) { ElMessage.error((e as Error).message) } finally { creating.value = false }
}

const scope = useScopedLoader(load)
</script>

<template>
  <div v-loading="loading" class="dashboard">
    <template v-if="data?.needs_merchant && auth.me?.platform_admin_entry">
      <div class="page-head">
        <div><span class="eyebrow">Platform administrator</span><h1>平台管理员账号已登录</h1><p>当前账号拥有平台管理入口，但不会在商户工作台中显示商户审核、支付渠道或跨商户数据。</p></div>
      </div>
      <section class="panel" style="padding:34px;max-width:760px">
        <h3 style="margin-top:0">前往独立的平台运营后台</h3>
        <p class="muted" style="line-height:1.9">平台管理员使用自己的账号体系、菜单和审计，与商户工作台分开。点击左侧“平台管理”或下方按钮，通过短时登录凭据进入平台运营后台。</p>
        <a href="/api/auth/platform-entry" target="_blank" rel="noopener" class="btn btn-primary" style="display:inline-block;margin-top:8px">进入平台管理后台 ↗</a>
        <p class="muted" style="font-size:12px;line-height:1.8;margin-top:18px">需要使用商户工作台管理应用、成员和收款时，请使用独立的商户账号登录，不要把商户成员身份加到平台员工账号上。</p>
      </section>
    </template>
    <template v-else-if="data?.needs_merchant">
      <div class="page-head"><div><span class="eyebrow">Welcome to Weimapay</span><h1>先创建一个商户工作空间</h1><p>你的账号已经准备好了。创建商户后可以配置收款应用、查看支付订单和经营数据；通过平台审核前只能使用测试渠道。</p></div></div>
      <div class="onboard-grid">
        <div class="panel onboard-card">
          <div class="onboard-art"><span>01</span><div class="art-ring"></div><div class="art-card"><i></i><i></i><i></i></div></div>
          <span class="eyebrow">New merchant</span><h3>填写最基本的资料</h3>
          <p>只需要展示名称和联系人信息。资质认证由实际签约的支付渠道完成，这里不收集证件附件。</p>
          <form class="onboard-form" @submit.prevent="createMerchant">
            <div class="field"><label>商户名称 *</label><input v-model="createForm.name" class="field-input" placeholder="例如：青禾数字服务" maxlength="100" /></div>
            <div class="form-grid">
              <div class="field"><label>联系人</label><input v-model="createForm.contact_name" class="field-input" placeholder="姓名" /></div>
              <div class="field"><label>联系电话</label><input v-model="createForm.contact_phone" class="field-input" placeholder="便于审核联系" /></div>
            </div>
            <div class="field"><label>备注</label><input v-model="createForm.remark" class="field-input" placeholder="主要业务或接入说明（可选）" maxlength="500" /></div>
            <button class="btn btn-primary" :disabled="creating">{{ creating ? '正在创建…' : '创建并提交审核' }} <span>→</span></button>
          </form>
        </div>
        <div class="onboard-side">
          <div class="onboard-step"><b>1</b><div><h4>创建商户</h4><p>生成待审核的商户资料，你自动成为所有者。</p></div></div>
          <div class="onboard-step"><b>2</b><div><h4>登记应用</h4><p>申请通过后配置应用、旧版接入号、通信密钥和回调域名。</p></div></div>
          <div class="onboard-step"><b>3</b><div><h4>开始测试</h4><p>用测试渠道验证创建、付款、查询与通知的完整链路。</p></div></div>
          <div class="onboard-note"><span>提示</span>商户在工作台整理资料并提交审核，平台在独立的运营后台审核。审核通过并开通正式渠道后才能收取真实款项。</div>
        </div>
      </div>
    </template>

    <template v-else-if="data">
      <div class="page-head">
        <div>
          <span class="eyebrow">Business at a glance</span>
          <h1>你好，{{ auth.displayName }}。</h1>
          <p>{{ merchant?.name }} · {{ scope.scopeLabel }}，过去 14 天的收款表现。数据按 {{ data.range.timezone }} 自然日汇总，金额为实际发生的支付与退款。</p>
        </div>
        <div class="actions">
          <button class="btn btn-ghost btn-sm" @click="showCreate = true">＋ 新建商户</button>
          <router-link to="/console/apps" class="btn btn-primary btn-sm">管理接入应用</router-link>
        </div>
      </div>

      <div v-if="merchant && merchant.status !== 'active'" class="callout warn" style="margin-bottom:18px">
        <span>!</span><div><strong>{{ merchant.status === 'suspended' ? '商户已被暂停' : '商户正在等待审核' }}。</strong>{{ merchant.review_reason || '平台审核通过并启用正式渠道后，才能使用旧接口或新接口收取真实款项。' }} 现在仍可整理应用和接入配置。</div>
      </div>

      <div class="stat-grid">
        <div class="stat-card dark"><div class="label"><span>成功收款</span><span>14 DAYS</span></div><div class="value">{{ money(data.totals.paid_amount) }}</div><div class="sub">{{ data.totals.paid_count }} 笔已确认支付</div></div>
        <div class="stat-card"><div class="label"><span>已退款</span><span>01</span></div><div class="value">{{ money(data.totals.refund_amount) }}</div><div class="sub">{{ data.totals.refund_count }} 笔退款</div></div>
        <div class="stat-card"><div class="label"><span>净收款</span><span>02</span></div><div class="value">{{ money(data.totals.net_amount) }}</div><div class="sub">成功收款减退款</div></div>
        <div class="stat-card warm"><div class="label"><span>估算费用</span><span>03</span></div><div class="value">{{ money(data.totals.fee_amount) }}</div><div class="sub">按每笔成功收款时的应用费率记录</div></div>
      </div>

      <div class="dash-grid">
        <section class="panel chart-panel">
          <div class="panel-head"><div><h3>每日成功收款</h3><p>{{ data.range.from }} 至 {{ data.range.to }} · {{ data.range.timezone }}</p></div><div class="chart-sum"><span>区间收款 <b>{{ money(chartTotal) }}</b></span><span class="legend">成功收款</span><span class="legend clay">退款</span></div></div>
          <div class="panel-body chart-body">
            <div class="chart-y"><span>{{ money(maxDaily) }}</span><span>{{ money(Math.round(maxDaily / 2)) }}</span><span>¥0</span></div>
            <div class="chart-bars">
              <div v-for="(d, i) in data.daily" :key="d.date" class="bar-column" :title="`${d.date} 收款 ${money(d.paid_amount)}，退款 ${money(d.refund_amount)}`">
                <div class="bar-stack">
                  <div v-if="d.refund_amount" class="bar refund" :style="{ height: Math.max(2, d.refund_amount / maxDaily * 170) + 'px' }"></div>
                  <div v-if="d.paid_amount" class="bar paid" :style="{ height: Math.max(4, d.paid_amount / maxDaily * 170) + 'px' }"></div>
                  <div v-if="!d.paid_amount && !d.refund_amount" class="bar-zero"></div>
                </div>
                <span v-if="i % 2 === 0 || i === data.daily.length - 1">{{ d.date.slice(5) }}</span>
              </div>
            </div>
          </div>
        </section>

        <aside class="side-stack">
          <div class="panel snapshot"><div class="panel-body">
            <span class="eyebrow">Snapshot</span><h3>收款质量</h3>
            <div class="snapshot-row"><span>期间创建支付单</span><b>{{ data.totals.created_count }}</b></div>
            <div class="snapshot-row"><span>成功确认笔数</span><b>{{ data.totals.paid_count }}</b></div>
            <div class="snapshot-row"><span>平均成功单金额</span><b>{{ money(averageTicket) }}</b></div>
            <div class="snapshot-row"><span>成功退款笔数</span><b>{{ data.totals.refund_count }}</b></div>
            <router-link to="/console/payments" class="btn btn-ghost btn-sm btn-block">查看全部支付单 →</router-link>
          </div></div>
        </aside>
      </div>

      <section class="panel recent-panel">
        <div class="panel-head"><div><h3>最近支付单</h3><p>新创建的订单会出现在这里</p></div><router-link to="/console/payments" class="link small-link">全部订单 →</router-link></div>
        <div class="data-table-wrap"><table class="data-table">
          <thead><tr><th>订单 / 商户订单号</th><th>应用与渠道</th><th>金额</th><th>状态</th><th>创建时间</th></tr></thead>
          <tbody>
            <tr v-for="p in data.recent_payments" :key="p.id" class="clickable" @click="router.push(`/console/payments/${p.id}`)">
              <td><b class="mono" style="font-size:12px">{{ p.order_no }}</b><span class="cell-sub">{{ p.merchant_order_no }}</span></td>
              <td>{{ p.app_name }}<span class="cell-sub">{{ channelName(p.channel) }} · {{ p.api_mode === 'legacy' ? '旧版接口' : '新接口' }}</span></td>
              <td class="num strong">{{ money(p.amount) }}</td>
              <td><span class="tag" :class="statusClass(p.status)">{{ paymentStatus[p.status] || p.status }}</span></td>
              <td class="muted">{{ dt(p.created_at) }}</td>
            </tr>
            <tr v-if="!data.recent_payments.length"><td colspan="5"><div class="empty"><strong>还没有支付单</strong>完成应用配置后，创建的第一笔测试支付会显示在这里。</div></td></tr>
          </tbody>
        </table></div>
      </section>
    </template>

    <el-dialog v-model="showCreate" title="新建商户" width="480px">
      <form class="form-grid" @submit.prevent="createMerchant">
        <div class="field full"><label>商户名称 *</label><input v-model="createForm.name" class="field-input" maxlength="100" /></div>
        <div class="field"><label>联系人</label><input v-model="createForm.contact_name" class="field-input" /></div>
        <div class="field"><label>联系电话</label><input v-model="createForm.contact_phone" class="field-input" /></div>
        <div class="field full"><label>备注</label><textarea v-model="createForm.remark" class="field-input" maxlength="500"></textarea></div>
        <div class="callout info full">新商户会进入待审核状态，当前账号自动成为所有者，并切换到新商户工作空间。</div>
        <div class="full" style="display:flex;justify-content:flex-end;gap:8px"><button type="button" class="btn btn-ghost" @click="showCreate=false">取消</button><button class="btn btn-primary" :disabled="creating">{{ creating ? '创建中…' : '创建商户' }}</button></div>
      </form>
    </el-dialog>
  </div>
</template>

<style scoped>
.dashboard { min-height:420px; }
.dash-grid { display:grid; grid-template-columns:minmax(0,1.7fr) minmax(250px,.68fr); gap:16px; margin-bottom:16px; align-items:start; }
.chart-panel { min-height:340px; }
.chart-sum { display:flex; align-items:center; gap:15px; font-size:11px; color:var(--muted); flex-wrap:wrap; }
.chart-sum b { color:var(--ink); font-family:Georgia,serif; font-size:15px; font-weight:500; margin-left:4px; }
.legend.clay::before { background:var(--clay); }
.chart-body { display:flex; gap:13px; height:224px; padding-bottom:20px; }
.chart-y { height:175px; display:flex; flex-direction:column; justify-content:space-between; color:#8d978f; font-size:10px; text-align:right; min-width:66px; padding-bottom:21px; }
.chart-bars { flex:1; display:flex; align-items:stretch; gap:min(14px,1.2vw); border-bottom:1px solid var(--line); padding-top:5px; }
.bar-column { flex:1; min-width:12px; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; gap:9px; height:100%; position:relative; }
.bar-stack { height:171px; width:100%; display:flex; align-items:flex-end; justify-content:center; gap:3px; position:relative; }
.bar { width:min(16px,42%); border-radius:5px 5px 2px 2px; transition:height .5s ease; min-height:2px; }
.bar.paid { background:linear-gradient(180deg,#2c8063,#1a5b45); } .bar.refund { background:#d49367; width:min(8px,26%); opacity:.85; }
.bar-zero { width:42%; height:3px; background:#e7e7dd; border-radius:3px; }
.bar-column > span { position:absolute; bottom:-21px; font-size:9px; color:#88948b; white-space:nowrap; }
.bar-column:hover .bar.paid { filter:brightness(1.1); }
.side-stack { display:flex; flex-direction:column; gap:16px; }
.snapshot h3,.pending-mini h3 { font-family:var(--serif); font-size:21px; font-weight:600; margin:12px 0 18px; }
.snapshot-row { display:flex; justify-content:space-between; align-items:center; padding:11px 0; border-bottom:1px solid #efeee6; font-size:12px; color:var(--muted); }
.snapshot-row b { color:var(--ink); font-weight:650; font-variant-numeric:tabular-nums; }
.snapshot .btn { margin-top:18px; }
.mini-head { display:flex; justify-content:space-between; align-items:center; }.mini-head .count { font-family:Georgia,serif; font-size:24px; color:var(--clay); }
.pending-mini { background:#f1e7dc; border-color:#e7d4c2; }
.pending-mini .eyebrow { color:#96613d; }
.mini-merchant { display:flex; align-items:center; gap:9px; margin-bottom:12px; }
.mini-avatar { width:29px; height:29px; display:grid; place-items:center; background:#f8f1e8; color:#7f563a; border-radius:8px; font-size:11px; font-weight:700; }
.mini-merchant b { display:block; font-size:12px; font-weight:650; } .mini-merchant small { display:block; color:#967a64; font-size:9px; margin-top:3px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:200px; }
.small-link { font-size:12px; }
.recent-panel { overflow:hidden; }
.onboard-grid { display:grid; grid-template-columns:1.05fr .95fr; gap:55px; align-items:center; max-width:1000px; }
.onboard-card { padding:32px; }
.onboard-art { height:115px; position:relative; overflow:hidden; background:#e9e4d8; border-radius:11px; margin-bottom:26px; display:flex; align-items:center; padding-left:30px; }
.onboard-art > span { position:relative; z-index:2; font-family:Georgia,serif; font-style:italic; font-size:48px; color:#b6ad9b; }
.art-ring { position:absolute; width:190px; height:190px; border:1px solid #d6ccba; border-radius:50%; right:-45px; top:-70px; box-shadow:0 0 0 30px rgba(255,255,255,.12); }
.art-card { position:absolute; right:55px; top:24px; width:150px; height:90px; border-radius:12px; background:var(--green-900); transform:rotate(-8deg); padding:15px; box-shadow:0 15px 30px rgba(20,50,39,.18); }
.art-card i { display:block; height:5px; background:rgba(255,255,255,.22); border-radius:4px; margin-bottom:8px; width:75%; } .art-card i:nth-child(2){width:45%}.art-card i:nth-child(3){width:60%;margin-top:16px;background:#dfa171;}
.onboard-card h3 { font-family:var(--serif); font-size:25px; font-weight:600; margin:11px 0 9px; }
.onboard-card > p { color:var(--muted); line-height:1.8; font-size:12px; margin-bottom:24px; }
.onboard-form { display:flex; flex-direction:column; gap:14px; }
.onboard-side { display:flex; flex-direction:column; gap:24px; }
.onboard-step { display:flex; gap:14px; align-items:flex-start; }
.onboard-step > b { width:28px; height:28px; border:1px solid #ccd4ca; border-radius:50%; display:grid; place-items:center; color:var(--green-700); font-family:Georgia,serif; font-size:13px; }
.onboard-step h4 { margin:4px 0 5px; font-size:13px; font-weight:650; } .onboard-step p { margin:0; color:var(--muted); font-size:12px; line-height:1.75; }
.onboard-note { margin-top:10px; padding:17px 18px; border-left:2px solid #d49a6d; background:#efe8dc; color:#6e624f; font-size:12px; line-height:1.85; border-radius:0 10px 10px 0; }
.onboard-note span { font-weight:700; color:#855c3c; margin-right:5px; }
@media(max-width:1080px){.dash-grid{grid-template-columns:1fr}.side-stack{display:grid;grid-template-columns:1fr 1fr}.onboard-grid{grid-template-columns:1fr;gap:30px}}
@media(max-width:700px){.side-stack{grid-template-columns:1fr}.chart-sum{display:none}.chart-y{min-width:52px}.chart-body{gap:7px}.onboard-card{padding:22px}}
</style>
