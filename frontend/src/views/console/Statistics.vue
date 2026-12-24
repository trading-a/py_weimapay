<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { channelName, money, paymentStatus, statusClass, timezoneLabel } from '../../utils/format'

const data = ref<any>(null)
const loading = ref(false)
const channels = ref<any[]>([])
const filters = reactive({ days: 30, channel: '' })
const periods = [7, 14, 30, 90]

const maxDaily = computed(() => Math.max(1, ...(data.value?.daily || []).map((d: any) => Math.max(d.paid_amount, d.refund_amount))))
const channelColors = ['#226f54', '#d38a59', '#52796f', '#c9a66b', '#7e8f7a', '#8b5e6b']
const statusLabel = (status: string) => paymentStatus[status] || status
const chartSummary = computed(() => {
  const daily = data.value?.daily || []
  const paid = daily.reduce((sum: number, d: any) => sum + d.paid_amount, 0)
  const refund = daily.reduce((sum: number, d: any) => sum + d.refund_amount, 0)
  return { paid, refund }
})

async function load() {
  loading.value = true
  try {
    const params: any = { days: filters.days, ...scope.scopeParams }
    if (filters.channel) params.channel = filters.channel
    data.value = await http.get('/console/statistics', { params })
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function setDays(value: number) { filters.days = value; load() }
function resetFilters() { filters.channel = ''; filters.days = 30; load() }

const scope = useScopedLoader(load)

onMounted(async () => {
  try {
    const res = await http.get('/console/channels') as any
    channels.value = res.items
  } catch { /* filters are optional */ }
})
</script>

<template>
  <div v-loading="loading" class="stats-page">
    <div class="page-head">
    <div><span class="eyebrow">Business intelligence</span><h1>数据统计</h1><p>按成功收款和退款的实际发生时间统计，数据按{{ timezoneLabel(data?.range?.timezone) }}自然日汇总。支付单状态单独展示，不把待付款、退款和失败混入收入。</p></div>
    </div>

    <div class="filter-bar panel-flat">
      <div class="periods">
        <button v-for="p in periods" :key="p" class="period-btn" :class="{ active: filters.days === p }" @click="setDays(p)">{{ p }} 天</button>
      </div>
      <div class="bar-divider"></div>
      <select v-model="filters.channel" class="field-select compact" @change="load">
        <option value="">全部渠道</option>
        <option v-for="c in channels" :key="c.code" :value="c.code">{{ c.display_name }}</option>
      </select>
      <button v-if="filters.channel || filters.days !== 30" class="btn btn-quiet btn-sm" @click="resetFilters">重置筛选</button>
      <span class="scope-note">范围：{{ scope.scopeLabel }}</span>
      <span class="bar-spacer"></span>
      <span class="range-label">{{ data?.range?.from }} — {{ data?.range?.to }} · 最近 {{ filters.days }} 天</span>
    </div>

    <template v-if="data">
      <div class="kpi-grid">
        <div class="kpi dark"><span>成功收款</span><strong>{{ money(data.totals.paid_amount) }}</strong><small>{{ data.totals.paid_count }} 笔 · 客单价 {{ money(data.totals.average_ticket) }}</small><i>01</i></div>
        <div class="kpi"><span>净收款</span><strong>{{ money(data.totals.net_amount) }}</strong><small>成功收款减去已发生退款</small><i>02</i></div>
        <div class="kpi clay"><span>已发生退款</span><strong>{{ money(data.totals.refund_amount) }}</strong><small>{{ data.totals.refund_count }} 笔退款</small><i>03</i></div>
        <div class="kpi"><span>平台费用</span><strong>{{ money(data.totals.fee_amount) }}</strong><small>按每笔成功收款时的费率快照累计</small><i>04</i></div>
      </div>

      <div class="stats-grid">
        <section class="panel trend-panel">
          <div class="panel-head">
            <div><h3>收退款趋势</h3><p>每日已确认的支付金额与退款金额</p></div>
            <div class="trend-legend"><span><i class="dot paid"></i>成功收款 {{ money(chartSummary.paid) }}</span><span><i class="dot refund"></i>退款 {{ money(chartSummary.refund) }}</span></div>
          </div>
          <div class="panel-body">
            <div class="trend-plot">
              <div class="y-axis"><span>{{ money(maxDaily) }}</span><span>{{ money(Math.round(maxDaily / 2)) }}</span><span>¥0</span></div>
              <div class="bars">
                <div v-for="(d, index) in data.daily" :key="d.date" class="column" :title="`${d.date}：收款 ${money(d.paid_amount)}（${d.paid_count} 笔），退款 ${money(d.refund_amount)}（${d.refund_count} 笔），费用 ${money(d.fee_amount)}`">
                  <div class="stack">
                    <div v-if="d.refund_amount" class="bar refund" :style="{ height: Math.max(2, d.refund_amount / maxDaily * 190) + 'px' }"></div>
                    <div v-if="d.paid_amount" class="bar paid" :style="{ height: Math.max(4, d.paid_amount / maxDaily * 190) + 'px' }"></div>
                    <div v-if="!d.paid_amount && !d.refund_amount" class="zero"></div>
                  </div>
                  <span class="x-label" v-if="filters.days <= 14 || index % Math.ceil(filters.days / 10) === 0 || index === data.daily.length - 1">{{ d.date.slice(5) }}</span>
                </div>
              </div>
            </div>
            <div class="metric-line"><div><span>期间创建支付单</span><b>{{ data.totals.created_count }}</b></div><div><span>成功确认</span><b>{{ data.totals.paid_count }}</b></div><div><span>成功退款</span><b>{{ data.totals.refund_count }}</b></div><div><span>净额率</span><b>{{ data.totals.paid_amount ? Math.round(data.totals.net_amount / data.totals.paid_amount * 100) : 0 }}%</b></div></div>
          </div>
        </section>

        <section class="panel channel-panel">
        <div class="panel-head"><div><h3>各支付方式收款</h3><p>成功收款金额占比</p></div></div>
          <div class="panel-body">
            <template v-if="data.channels.length">
              <div v-for="(c, i) in data.channels" :key="c.channel" class="channel-row">
                <div class="channel-row-head"><span><i class="dot" :style="{ background: channelColors[i % channelColors.length] }"></i>{{ c.display_name }}<small>{{ c.paid_count }} 笔</small></span><b>{{ money(c.paid_amount) }}</b></div>
                <div class="share-track"><div class="share-fill" :style="{ width: Math.max(2, c.share_bps / 100) + '%', background: channelColors[i % channelColors.length] }"></div></div>
                <div class="share-caption">{{ (c.share_bps / 100).toFixed(1) }}%</div>
              </div>
            </template>
            <div v-else class="mini-empty"><strong>暂无成功收款</strong><span>当前筛选条件下没有已确认的支付。</span></div>
            <div class="channel-foot" v-if="data.channels.length"><span>占比按成功金额计算</span><span>合计 {{ money(data.totals.paid_amount) }}</span></div>
          </div>
        </section>
      </div>

      <div class="lower-grid">
        <section class="panel">
        <div class="panel-head"><div><h3>支付单状态分布</h3><p>期间创建的支付单，按当前状态查看</p></div></div>
          <div class="panel-body status-list">
            <div v-for="item in data.status_breakdown" :key="item.status" class="status-row">
              <span class="tag" :class="statusClass(item.status)">{{ statusLabel(item.status) }}</span>
              <div class="status-track"><div :class="['status-fill', statusClass(item.status)]" :style="{ width: Math.max(2, data.totals.created_count ? item.count / data.totals.created_count * 100 : 0) + '%' }"></div></div>
              <b>{{ item.count }} 笔</b><span>{{ money(item.amount) }}</span>
            </div>
            <div v-if="!data.status_breakdown.length" class="mini-empty"><strong>暂无支付单</strong><span>当前筛选条件下没有创建的订单。</span></div>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head"><div><h3>应用贡献</h3><p>成功收款按应用汇总</p></div></div>
          <div class="panel-body app-list">
            <div v-for="a in data.apps" :key="a.app_public_id" class="app-row"><div><b>{{ a.app_name }}</b><small class="mono">{{ a.app_public_id }}</small></div><div class="app-numbers"><strong>{{ money(a.paid_amount) }}</strong><small>{{ a.paid_count }} 笔</small></div></div>
            <div v-if="!data.apps.length" class="mini-empty"><strong>暂无应用数据</strong><span>成功收款产生后会出现在这里。</span></div>
          </div>
        </section>
      </div>

    </template>
  </div>
</template>

<style scoped>
.stats-page { min-height:460px; }
.filter-bar { display:flex; align-items:center; gap:12px; flex-wrap:wrap; padding:11px 14px; margin-bottom:16px; border-radius:13px; background:#fbfaf4; }
.periods { display:flex; padding:3px; background:#e9e8de; border-radius:10px; gap:2px; }
.period-btn { border:0; background:transparent; border-radius:8px; padding:7px 12px; cursor:pointer; font-size:11px; font-weight:600; color:#69736b; }
.period-btn.active { background:#fffdf8; color:var(--green-800); box-shadow:0 2px 7px rgba(30,50,35,.08); }
.bar-divider { width:1px; height:22px; background:var(--line); }
.field-select.compact { width:auto; min-width:118px; padding:8px 28px 8px 10px; font-size:11px; }
.bar-spacer { flex:1; }
.range-label { color:#909990; font-size:10px; }
.kpi-grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:13px; margin-bottom:15px; }
.kpi { position:relative; overflow:hidden; background:var(--card); border:1px solid var(--line); border-radius:15px; padding:18px 18px 16px; min-height:126px; }
.kpi > span { display:block; color:var(--muted); font-size:11px; font-weight:600; }
.kpi strong { display:block; font-family:Georgia,"Times New Roman",serif; font-size:30px; line-height:1.3; font-weight:500; letter-spacing:-.03em; margin:11px 0 5px; font-variant-numeric:tabular-nums; }
.kpi small { color:var(--muted); font-size:10px; }
.kpi i { position:absolute; right:14px; top:13px; font-family:Georgia,serif; font-size:20px; font-style:italic; color:#c9c8ba; opacity:.55; }
.kpi.dark { background:var(--green-900); border-color:var(--green-900); color:#f7f4e8; box-shadow:0 14px 32px rgba(16,62,50,.16); }
.kpi.dark span,.kpi.dark small { color:#a8bdaf; } .kpi.dark i { color:#628274; }
.kpi.clay { background:#ecdfd2; border-color:#e3d1bf; } .kpi.clay i { color:#b89e86; }
.stats-grid { display:grid; grid-template-columns:minmax(0,1.55fr) minmax(270px,.62fr); gap:15px; margin-bottom:15px; align-items:stretch; }
.trend-panel .panel-head,.channel-panel .panel-head,.lower-grid .panel-head { padding:18px 20px; }
.trend-legend { display:flex; gap:15px; color:var(--muted); font-size:10px; flex-wrap:wrap; }
.dot { display:inline-block; width:7px; height:7px; border-radius:3px; margin-right:6px; vertical-align:middle; }
.dot.paid { background:var(--green-700); } .dot.refund { background:#d5996c; }
.trend-plot { display:flex; gap:12px; padding-top:7px; }
.y-axis { width:62px; height:218px; display:flex; flex-direction:column; justify-content:space-between; text-align:right; color:#95a097; font-size:9px; padding-bottom:20px; }
.bars { flex:1; min-width:0; height:235px; display:flex; align-items:stretch; gap:min(12px,1.2vw); border-bottom:1px solid var(--line); padding-top:8px; }
.column { flex:1; min-width:8px; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; height:100%; position:relative; }
.stack { display:flex; align-items:flex-end; justify-content:center; gap:2px; height:195px; width:100%; }
.bar { min-height:2px; border-radius:5px 5px 2px 2px; }
.bar.paid { width:min(16px,42%); background:linear-gradient(180deg,#34866a,#1a5e48); transition:height .4s; }
.bar.refund { width:min(8px,25%); background:#d59b70; opacity:.85; min-height:2px; }
.zero { width:35%; height:2px; background:#e5e4da; border-radius:2px; }
.x-label { position:absolute; bottom:-21px; font-size:9px; color:#909a92; white-space:nowrap; }
.column:hover .bar.paid { filter:brightness(1.12); }
.metric-line { display:grid; grid-template-columns:repeat(4,1fr); gap:12px; border-top:1px solid #efeee6; padding-top:16px; margin-top:16px; }
.metric-line span { display:block; font-size:10px; color:var(--muted); margin-bottom:5px; } .metric-line b { font-family:Georgia,serif; font-size:19px; font-weight:500; }
.channel-panel .panel-body { padding:20px; }
.channel-row { margin-bottom:21px; }
.channel-row-head { display:flex; justify-content:space-between; align-items:center; font-size:12px; margin-bottom:9px; }
.channel-row-head span { font-weight:600; } .channel-row-head small { color:var(--muted); font-weight:400; margin-left:8px; font-size:10px; }
.channel-row-head b { font-family:Georgia,serif; font-weight:500; font-size:15px; }
.share-track { height:6px; background:#efeee5; border-radius:999px; overflow:hidden; }
.share-fill { height:100%; border-radius:999px; transition:width .5s ease; }
.share-caption { text-align:right; color:#929b93; font-size:9px; margin-top:5px; }
.channel-foot { display:flex; justify-content:space-between; border-top:1px solid #efeee6; padding-top:13px; color:#929b93; font-size:10px; }
.lower-grid { display:grid; grid-template-columns:1fr 1fr; gap:15px; margin-bottom:15px; }
.status-list,.app-list { padding:18px 20px; }
.status-row { display:flex; align-items:center; gap:9px; margin-bottom:15px; font-size:11px; }
.status-row:last-child { margin-bottom:0; }
.status-row .tag { flex:0 0 75px; justify-content:center; }
.status-track { flex:1; height:5px; background:#efeee6; border-radius:99px; overflow:hidden; min-width:35px; }
.status-fill { height:100%; border-radius:99px; background:#a8b6aa; }.status-fill.ok { background:var(--green-600); }.status-fill.warn { background:#c59a4e; }.status-fill.danger { background:#c67f73; }
.status-row b { flex:0 0 34px; text-align:right; font-weight:600; } .status-row > span:last-child { flex:0 0 58px; text-align:right; color:var(--muted); font-variant-numeric:tabular-nums; }
.app-row { display:flex; justify-content:space-between; align-items:center; padding:11px 0; border-bottom:1px solid #f0eee6; }.app-row:last-child{border-bottom:0}
.app-row b { display:block; font-size:12px; font-weight:650; } .app-row small { display:block; color:var(--muted); font-size:9px; margin-top:3px; }.app-numbers { text-align:right; }.app-numbers strong { font-family:Georgia,serif; font-size:15px; font-weight:500; }.app-numbers small { margin-top:2px; }
.mini-empty { display:flex; flex-direction:column; align-items:center; justify-content:center; min-height:130px; color:var(--muted); font-size:11px; text-align:center; gap:5px; }.mini-empty strong{color:var(--ink);font-size:12px}
.small-link { font-size:11px; }
.merchant-panel { margin-bottom:10px; }
@media(max-width:1150px){.kpi-grid{grid-template-columns:repeat(2,1fr)}.stats-grid{grid-template-columns:1fr}.lower-grid{grid-template-columns:1fr}}
@media(max-width:650px){.kpi-grid{grid-template-columns:1fr}.metric-line{grid-template-columns:repeat(2,1fr)}.bar-divider{display:none}.range-label{flex-basis:100%}}
</style>
