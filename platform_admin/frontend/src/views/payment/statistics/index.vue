<template>
  <div class="page-container" v-loading="loading">
    <div class="page-header"><div><h2>数据统计</h2><p>默认全平台成功收款、退款、渠道与应用贡献；按商户、应用筛选只收窄本页结果。</p></div></div>
    <div class="search-panel">
      <el-radio-group v-model="filters.days" @change="load">
        <el-radio-button :value="7">7 天</el-radio-button><el-radio-button :value="14">14 天</el-radio-button><el-radio-button :value="30">30 天</el-radio-button><el-radio-button :value="90">90 天</el-radio-button>
      </el-radio-group>
      <el-select v-model="filters.channel" clearable placeholder="全部渠道" style="width: 125px" @change="load"><el-option label="微信支付" value="wechat_qr" /><el-option label="支付宝" value="alipay_qr" /></el-select>
      <BusinessScopeFilter
        :merchants="scope.merchants.value"
        :apps="scope.apps.value"
        :merchant-id="scope.merchantId.value"
        :app-public-id="scope.appPublicId.value"
        :has-scope="scope.hasScope.value"
        @merchant-change="scope.changeMerchant"
        @app-change="scope.changeApp"
        @clear="scope.clearScope"
      />
    </div>
    <template v-if="data">
      <div class="stat-grid">
        <div class="stat-card hero"><span>成功收款</span><strong>{{ money(data.totals.paid_amount) }}</strong><small>{{ data.totals.paid_count }} 笔 · 客单价 {{ money(data.totals.average_ticket) }}</small></div>
        <div class="stat-card"><span>净收款</span><strong>{{ money(data.totals.net_amount) }}</strong><small>成功收款减退款</small></div>
        <div class="stat-card"><span>已发生退款</span><strong>{{ money(data.totals.refund_amount) }}</strong><small>{{ data.totals.refund_count }} 笔</small></div>
        <div class="stat-card"><span>平台佣金</span><strong>{{ money(data.totals.commission_amount) }}</strong><small>期间创建 {{ data.totals.created_count }} 笔支付单</small></div>
      </div>
      <div class="chart-grid">
        <el-card shadow="never">
          <template #header><b>收退款趋势</b><span class="muted range">{{ data.range.from }} — {{ data.range.to }}</span></template>
          <div ref="chartRef" style="height: 320px; width: 100%" />
        </el-card>
        <el-card shadow="never">
          <template #header><b>渠道贡献</b></template>
          <div v-for="c in data.channels" :key="c.channel" class="channel-row">
            <div class="channel-line"><span>{{ c.display_name }} <small>{{ c.paid_count }} 笔</small></span><b>{{ money(c.paid_amount) }}</b></div>
            <el-progress :percentage="Math.round(c.share_bps / 100)" :stroke-width="8" :show-text="false" />
            <div class="share">{{ (c.share_bps / 100).toFixed(1) }}%</div>
          </div>
          <el-empty v-if="!data.channels.length" description="暂无成功收款" :image-size="60" />
        </el-card>
      </div>
      <div class="lower-grid">
        <el-card shadow="never">
          <template #header><b>创建单状态分布</b></template>
          <el-table :data="data.status_breakdown" size="small" empty-text="暂无支付单">
            <el-table-column label="状态" min-width="110"><template #default="{ row }"><el-tag :type="tagType(row.status)">{{ paymentStatus[row.status] || row.status }}</el-tag></template></el-table-column>
            <el-table-column prop="count" label="笔数" width="90" />
            <el-table-column label="金额" width="120" align="right"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
          </el-table>
        </el-card>
        <el-card shadow="never">
          <template #header><b>应用贡献</b></template>
          <el-table :data="data.apps" size="small" empty-text="暂无应用数据">
            <el-table-column prop="app_name" label="应用" min-width="130" />
            <el-table-column prop="paid_count" label="笔数" width="70" />
            <el-table-column label="成功金额" width="120" align="right"><template #default="{ row }">{{ money(row.paid_amount) }}</template></el-table-column>
          </el-table>
        </el-card>
      </div>
      <el-card shadow="never" style="margin-top: 16px">
        <template #header><b>商户表现</b></template>
        <el-table :data="data.merchants" size="small" empty-text="当前筛选条件下没有商户">
          <el-table-column prop="merchant_name" label="商户" min-width="180" />
          <el-table-column prop="paid_count" label="成功笔数" width="100" />
          <el-table-column label="成功收款" width="140" align="right"><template #default="{ row }">{{ money(row.paid_amount) }}</template></el-table-column>
          <el-table-column label="已退款" width="120" align="right"><template #default="{ row }">{{ money(row.refund_amount) }}</template></el-table-column>
          <el-table-column label="净额" width="140" align="right"><template #default="{ row }">{{ money(row.paid_amount - row.refund_amount) }}</template></el-table-column>
        </el-table>
      </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import * as echarts from 'echarts'
import { http } from '@/api/request'
import BusinessScopeFilter from '@/components/BusinessScopeFilter.vue'
import { useBusinessScope } from '@/composables/useBusinessScope'
import { money, paymentStatus, tagType } from '@/utils/payment'

const data = ref<any>(null)
const loading = ref(false)
const filters = reactive({ days: 30, channel: '' })
const chartRef = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

function renderChart() {
  if (!chartRef.value || !data.value) return
  chart = chart || echarts.init(chartRef.value)
  chart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['成功收款', '退款'], top: 0, textStyle: { color: '#6c7b70' } },
    grid: { left: 55, right: 20, top: 42, bottom: 35 },
    xAxis: { type: 'category', data: data.value.daily.map((d: any) => d.date.slice(5)), axisLabel: { color: '#89968d', interval: filters.days > 14 ? 'auto' : 0 }, axisLine: { lineStyle: { color: '#dfe4dc' } } },
    yAxis: { type: 'value', axisLabel: { color: '#89968d', formatter: (v: number) => `¥${(v / 100).toFixed(0)}` }, splitLine: { lineStyle: { color: '#eef1ea' } } },
    series: [
      { name: '成功收款', type: 'bar', data: data.value.daily.map((d: any) => d.paid_amount), itemStyle: { color: '#2f7f63', borderRadius: [4, 4, 0, 0] }, barMaxWidth: 18 },
      { name: '退款', type: 'bar', data: data.value.daily.map((d: any) => d.refund_amount), itemStyle: { color: '#d3986a', borderRadius: [4, 4, 0, 0] }, barMaxWidth: 10 },
    ],
  })
}
async function load() {
  loading.value = true
  try {
    data.value = await http.get<any>('/payment-admin/statistics', { params: { days: filters.days, channel: filters.channel || undefined, ...scope.scopeParams.value } })
    await nextTick()
    renderChart()
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function onResize() { chart?.resize() }
const scope = useBusinessScope(load)
onMounted(async () => {
  window.addEventListener('resize', onResize)
})
onBeforeUnmount(() => { window.removeEventListener('resize', onResize); chart?.dispose() })
</script>

<style scoped>
.stat-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 16px; }
.stat-card { background: #fff; border: 1px solid #e8e6df; border-radius: 12px; padding: 18px 20px; }
.stat-card span { display: block; color: #818a84; font-size: 12px; }
.stat-card strong { display: block; margin: 10px 0 5px; font-family: Georgia, serif; font-size: 29px; font-weight: 500; color: #1b3d31; }
.stat-card small { color: #9aa29c; font-size: 11px; }
.stat-card.hero { background: #123e32; border-color: #123e32; }
.stat-card.hero span, .stat-card.hero small { color: #a9c1b3; } .stat-card.hero strong { color: #fffdf5; }
.chart-grid { display: grid; grid-template-columns: 1.55fr 0.75fr; gap: 16px; }
.lower-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 16px; }
.range { margin-left: 10px; font-size: 12px; }
.channel-row { margin-bottom: 23px; }
.channel-line { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 8px; }
.channel-line small { color: #929b95; }
.share { text-align: right; font-size: 11px; color: #929b95; margin-top: 4px; }
@media (max-width: 1100px) { .stat-grid { grid-template-columns: repeat(2, 1fr); } .chart-grid, .lower-grid { grid-template-columns: 1fr; } }
</style>
