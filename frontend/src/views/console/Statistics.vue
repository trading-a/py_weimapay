<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { channelName, dt, money, paymentStatus, statusClass, statusTagType, timezoneLabel } from '../../utils/format'

const router = useRouter()
const data = ref<any>(null)
const loading = ref(true)
const loadFailed = ref(false)
const channels = ref<any[]>([])
const filters = reactive({ days: 30, channel: '' })
const qrSearch = ref('')
const qrSort = ref<'paid_amount' | 'paid_count' | 'refund_amount' | 'net_amount'>('paid_amount')
const idleExpanded = ref(false)
const qrDetail = reactive<any>({ visible: false, row: null, loading: false, items: [], error: '' })
const periods = [7, 14, 30, 90]
let requestSeq = 0

const maxDaily = computed(() => Math.max(1, ...(data.value?.daily || []).map((d: any) => Math.max(d.paid_amount, d.refund_amount))))
const channelColors = ['#2563eb', '#0ea5e9', '#14b8a6', '#f59e0b', '#6366f1', '#64748b']
const statusLabel = (status: string) => paymentStatus[status] || status
const qrStatusLabel = (status: string) => ({ active: '生效中', disabled: '已停用', deleted: '已删除' }[status] || status)
const qrStatusTagType = (status: string) => ({ active: 'success', disabled: 'info', deleted: 'warning' }[status] || 'info')
const chartSummary = computed(() => {
  const daily = data.value?.daily || []
  const paid = daily.reduce((sum: number, d: any) => sum + d.paid_amount, 0)
  const refund = daily.reduce((sum: number, d: any) => sum + d.refund_amount, 0)
  return { paid, refund }
})
const filteredQrcodes = computed(() => {
  const term = qrSearch.value.trim().toLowerCase()
  const list = [...(data.value?.qrcodes || [])].filter((row: any) => {
    if (!term) return true
    return String(row.qrcode_name || '').toLowerCase().includes(term) || String(row.qrcode_public_id || '').toLowerCase().includes(term)
  })
  const key = qrSort.value
  return list.sort((a: any, b: any) => {
    if (b[key] !== a[key]) return b[key] - a[key]
    if (b.paid_amount !== a.paid_amount) return b.paid_amount - a.paid_amount
    return String(a.qrcode_name).localeCompare(String(b.qrcode_name))
  })
})
const miniTrend = (row: any) => (row.trend || []).slice(-14)
const miniTrendMax = (row: any) => Math.max(1, ...miniTrend(row))
const detailTrendMax = computed(() => Math.max(1, ...(qrDetail.row?.trend || [])))

function openQrDetail(row: any) {
  qrDetail.visible = true
  qrDetail.row = row
  qrDetail.items = []
  qrDetail.error = ''
  qrDetail.loading = true
  const params: any = {
    page: 1,
    page_size: 5,
    qrcode_public_id: row.qrcode_public_id,
    ...scope.scopeParams,
  }
  if (data.value?.range?.from) params.date_from = data.value.range.from
  if (data.value?.range?.to) params.date_to = data.value.range.to
  http.get('/console/payments', { params })
    .then((res: any) => {
      if (qrDetail.row?.qrcode_public_id !== row.qrcode_public_id) return
      qrDetail.items = res.items || []
    })
    .catch((e: any) => {
      if (qrDetail.row?.qrcode_public_id !== row.qrcode_public_id) return
      qrDetail.error = e?.message || '最近订单加载失败'
    })
    .finally(() => {
      if (qrDetail.row?.qrcode_public_id === row.qrcode_public_id) qrDetail.loading = false
    })
}

function viewQrOrders(qrcodePublicId: string) {
  qrDetail.visible = false
  router.push({ path: '/console/payments', query: { qrcode_public_id: qrcodePublicId } })
}

async function load() {
  const seq = ++requestSeq
  loading.value = true
  loadFailed.value = false
  try {
    const params: any = { days: filters.days, ...scope.scopeParams }
    if (filters.channel) params.channel = filters.channel
    const res = await http.get('/console/statistics', { params })
    if (seq !== requestSeq) return
    data.value = res
  } catch (e) {
    if (seq !== requestSeq) return
    if (!data.value) loadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function resetFilters() {
  filters.channel = ''
  filters.days = 30
  void load()
}

const scope = useScopedLoader(load)

onMounted(async () => {
  try {
    const res = await http.get('/console/channels') as any
    channels.value = res.items || []
  } catch { /* 渠道筛选项读取失败时仍可查看全部渠道 */ }
})
</script>

<template>
  <div class="console-page stats-page">
    <ConsolePageHeader
      title="数据统计"
      :description="`按成功收款和退款的实际发生时间统计，数据按${timezoneLabel(data?.range?.timezone)}自然日汇总。支付单状态单独展示，不把待付款、退款和失败混入收入。`"
    />

    <section class="console-card stats-filter">
      <el-radio-group v-model="filters.days" @change="load">
        <el-radio-button v-for="p in periods" :key="p" :value="p">{{ p }} 天</el-radio-button>
      </el-radio-group>
      <el-select v-model="filters.channel" clearable placeholder="全部渠道" style="width: 160px" @change="load">
        <el-option v-for="c in channels" :key="c.code" :label="c.display_name" :value="c.code" />
      </el-select>
      <el-button v-if="filters.channel || filters.days !== 30" @click="resetFilters">重置筛选</el-button>
      <span class="stats-filter__scope">范围：{{ scope.scopeLabel }}</span>
      <span class="stats-filter__range">
        {{ data?.range?.from || '—' }} 至 {{ data?.range?.to || '—' }} · 最近 {{ filters.days }} 天
      </span>
    </section>

    <div v-loading="loading" element-loading-text="正在加载经营统计…" class="stats-content">
      <template v-if="data">
        <div class="console-metrics">
          <div class="console-metric console-metric--primary">
            <div class="console-metric__label">成功收款</div>
            <div class="console-metric__value">{{ money(data.totals.paid_amount) }}</div>
            <div class="console-metric__sub">{{ data.totals.paid_count }} 笔 · 客单价 {{ money(data.totals.average_ticket) }}</div>
          </div>
          <div class="console-metric">
            <div class="console-metric__label">净收款</div>
            <div class="console-metric__value">{{ money(data.totals.net_amount) }}</div>
            <div class="console-metric__sub">成功收款减去已发生退款</div>
          </div>
          <div class="console-metric console-metric--warning">
            <div class="console-metric__label">已发生退款</div>
            <div class="console-metric__value">{{ money(data.totals.refund_amount) }}</div>
            <div class="console-metric__sub">{{ data.totals.refund_count }} 笔退款</div>
          </div>
          <div class="console-metric">
            <div class="console-metric__label">平台佣金</div>
            <div class="console-metric__value">{{ money(data.totals.commission_amount) }}</div>
            <div class="console-metric__sub">按每笔成功收款时的佣金费率从预付款账户扣除</div>
          </div>
        </div>

        <div class="stats-grid">
          <section class="console-card stats-trend">
            <div class="console-card__head">
              <div><h3>收退款趋势</h3><p>每日已确认的支付金额与退款金额</p></div>
              <div class="stats-legend">
                <span><i class="paid"></i>成功收款 {{ money(chartSummary.paid) }}</span>
                <span><i class="refund"></i>退款 {{ money(chartSummary.refund) }}</span>
              </div>
            </div>
            <div class="stats-trend__plot">
              <div class="stats-trend__axis"><span>{{ money(maxDaily) }}</span><span>{{ money(Math.round(maxDaily / 2)) }}</span><span>¥0</span></div>
              <div class="stats-trend__bars">
                <div
                  v-for="(d, index) in data.daily"
                  :key="d.date"
                  class="stats-trend__column"
                  :title="`${d.date}：收款 ${money(d.paid_amount)}（${d.paid_count} 笔），退款 ${money(d.refund_amount)}（${d.refund_count} 笔），佣金 ${money(d.commission_amount)}`"
                >
                  <div class="stats-trend__stack">
                    <div v-if="d.refund_amount" class="stats-trend__refund" :style="{ height: Math.max(2, d.refund_amount / maxDaily * 190) + 'px' }"></div>
                    <div v-if="d.paid_amount" class="stats-trend__paid" :style="{ height: Math.max(4, d.paid_amount / maxDaily * 190) + 'px' }"></div>
                    <div v-if="!d.paid_amount && !d.refund_amount" class="stats-trend__zero"></div>
                  </div>
                  <span v-if="filters.days <= 14 || index % Math.ceil(filters.days / 10) === 0 || index === data.daily.length - 1">{{ d.date.slice(5) }}</span>
                </div>
              </div>
            </div>
            <div class="stats-trend__metrics">
              <div><span>期间创建支付单</span><b>{{ data.totals.created_count }}</b></div>
              <div><span>成功确认</span><b>{{ data.totals.paid_count }}</b></div>
              <div><span>成功退款</span><b>{{ data.totals.refund_count }}</b></div>
              <div><span>净额率</span><b>{{ data.totals.paid_amount ? Math.round(data.totals.net_amount / data.totals.paid_amount * 100) : 0 }}%</b></div>
            </div>
          </section>

          <section class="console-card stats-channels">
            <div class="console-card__head"><div><h3>各支付方式收款</h3><p>成功收款金额占比</p></div></div>
            <template v-if="data.channels.length">
              <div v-for="(c, i) in data.channels" :key="c.channel" class="stats-channel-row">
                <div class="stats-channel-row__head">
                  <span><i :style="{ background: channelColors[i % channelColors.length] }"></i>{{ c.display_name }}<small>{{ c.paid_count }} 笔</small></span>
                  <b>{{ money(c.paid_amount) }}</b>
                </div>
                <div class="stats-share-track"><div :style="{ width: Math.max(2, c.share_bps / 100) + '%', background: channelColors[i % channelColors.length] }"></div></div>
                <div class="stats-share-caption">{{ (c.share_bps / 100).toFixed(1) }}%</div>
              </div>
              <div class="stats-channel-foot"><span>占比按成功金额计算</span><span>合计 {{ money(data.totals.paid_amount) }}</span></div>
            </template>
            <div v-else class="console-empty console-empty--small"><strong>暂无成功收款</strong><span>当前筛选条件下没有已确认的支付。</span></div>
          </section>
        </div>

        <section class="console-card stats-qrcodes">
          <div class="console-card__head stats-qrcodes__head">
            <div>
              <h3>收款二维码表现</h3>
              <p>按支付单归属统计成功收款与退款；退款按原支付单归属二维码，已删除码保留历史名称。</p>
            </div>
            <div class="stats-qrcodes__tools">
              <el-input v-model="qrSearch" clearable placeholder="搜索二维码名称或 ID" style="width: 220px" />
              <el-select v-model="qrSort" style="width: 160px">
                <el-option label="按成功收款排序" value="paid_amount" />
                <el-option label="按成功笔数排序" value="paid_count" />
                <el-option label="按退款金额排序" value="refund_amount" />
                <el-option label="按净收款排序" value="net_amount" />
              </el-select>
            </div>
          </div>

          <div v-if="data.qrcodes.length" class="stats-qr-summary">
            <span class="stats-qr-chip">本期有收款二维码 <b>{{ data.qrcodes.length }}</b> 个</span>
            <span class="stats-qr-chip">第一名 <b>{{ data.qrcodes[0].qrcode_name }}</b> · {{ money(data.qrcodes[0].paid_amount) }}</span>
            <span v-if="data.qrcode_other.paid_amount || data.qrcode_other.refund_amount" class="stats-qr-chip stats-qr-chip--other">其他/未关联 <b>{{ money(data.qrcode_other.paid_amount) }}</b></span>
          </div>

          <el-table
            v-if="filteredQrcodes.length"
            :data="filteredQrcodes"
            class="stats-qr-table"
            max-height="420"
            @row-click="openQrDetail"
          >
            <el-table-column label="收款二维码" min-width="220">
              <template #default="{ row }">
                <div class="stats-qr-name">
                  {{ row.qrcode_name }}
                  <el-tag :type="qrStatusTagType(row.qrcode_status)" size="small" effect="plain">{{ qrStatusLabel(row.qrcode_status) }}</el-tag>
                </div>
                <div class="stats-qr-sub"><code>{{ row.qrcode_public_id }}</code> · {{ channelName(row.channel) }}</div>
              </template>
            </el-table-column>
            <el-table-column label="成功笔数" width="90" align="right">
              <template #default="{ row }">{{ row.paid_count }} 笔</template>
            </el-table-column>
            <el-table-column label="成功收款" width="120" align="right">
              <template #default="{ row }"><b>{{ money(row.paid_amount) }}</b></template>
            </el-table-column>
            <el-table-column label="已退款" width="100" align="right">
              <template #default="{ row }">{{ row.refund_amount ? money(row.refund_amount) : '—' }}</template>
            </el-table-column>
            <el-table-column label="净收款" width="120" align="right">
              <template #default="{ row }">{{ money(row.net_amount) }}</template>
            </el-table-column>
            <el-table-column label="客单价" width="100" align="right">
              <template #default="{ row }">{{ money(row.average_ticket) }}</template>
            </el-table-column>
            <el-table-column label="占比" width="150">
              <template #default="{ row }">
                <div class="stats-qr-share">
                  <div class="stats-qr-share__track"><div :style="{ width: Math.max(2, row.share_bps / 100) + '%' }"></div></div>
                  <span>{{ (row.share_bps / 100).toFixed(1) }}%</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="趋势" width="112">
              <template #default="{ row }">
                <div class="stats-qr-spark" :title="`最近 ${miniTrend(row).length} 天成功收款趋势`">
                  <i v-for="(v, i) in miniTrend(row)" :key="i" :style="{ height: Math.max(2, v / miniTrendMax(row) * 32) + 'px' }"></i>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="140" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click.stop="openQrDetail(row)">详情</el-button>
                <el-button link type="primary" @click.stop="viewQrOrders(row.qrcode_public_id)">查看订单</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div v-else class="console-empty console-empty--small">
            <strong>暂无匹配的二维码收款</strong>
            <span>当前筛选条件下没有二维码收款数据，或搜索词没有匹配结果。</span>
          </div>

          <div v-if="data.qrcode_other.paid_amount || data.qrcode_other.refund_amount || data.qrcode_other.paid_count" class="stats-qr-other">
            <div>
              <b>其他/未关联二维码支付</b>
              <span>测试渠道或历史未记录归属的支付，不参与二维码排名</span>
            </div>
            <div class="stats-qr-other__numbers">
              <span>收款 {{ money(data.qrcode_other.paid_amount) }} · {{ data.qrcode_other.paid_count }} 笔</span>
              <span>退款 {{ money(data.qrcode_other.refund_amount) }}</span>
              <span>净额 {{ money(data.qrcode_other.net_amount) }}</span>
              <b>{{ (data.qrcode_other.share_bps / 100).toFixed(1) }}%</b>
            </div>
          </div>

          <div v-if="data.idle_qrcode_count" class="stats-qr-idle">
            <button type="button" class="stats-qr-idle__toggle" @click="idleExpanded = !idleExpanded">
              本期未收款的有效码 {{ data.idle_qrcode_count }} 个
              <span>{{ idleExpanded ? '收起' : '展开' }}</span>
            </button>
            <div v-if="idleExpanded" class="stats-qr-idle__list">
              <button
                v-for="qr in data.idle_qrcodes"
                :key="qr.qrcode_public_id"
                type="button"
                class="stats-qr-idle__item"
                :title="`${qr.name} · ${qr.qrcode_public_id}`"
                @click="viewQrOrders(qr.qrcode_public_id)"
              >
                {{ qr.name }}<small>{{ qr.qrcode_public_id }}</small>
              </button>
              <span v-if="data.idle_qrcode_count > data.idle_qrcodes.length" class="console-muted">仅显示前 {{ data.idle_qrcodes.length }} 个</span>
            </div>
          </div>
        </section>

        <div class="stats-lower">
          <section class="console-card">
            <div class="console-card__head"><div><h3>支付单状态分布</h3><p>期间创建的支付单，按当前状态查看</p></div></div>
            <div v-if="data.status_breakdown.length" class="stats-status-list">
              <div v-for="item in data.status_breakdown" :key="item.status" class="stats-status-row">
                <el-tag :type="statusTagType(item.status)" size="small">{{ statusLabel(item.status) }}</el-tag>
                <div class="stats-status-track"><div :class="['stats-status-fill', statusClass(item.status)]" :style="{ width: Math.max(2, data.totals.created_count ? item.count / data.totals.created_count * 100 : 0) + '%' }"></div></div>
                <b>{{ item.count }} 笔</b>
                <span>{{ money(item.amount) }}</span>
              </div>
            </div>
            <div v-else class="console-empty console-empty--small"><strong>暂无支付单</strong><span>当前筛选条件下没有创建的订单。</span></div>
          </section>

          <section class="console-card">
            <div class="console-card__head"><div><h3>应用贡献</h3><p>成功收款按应用汇总</p></div></div>
            <template v-if="data.apps.length">
              <div v-for="a in data.apps" :key="a.app_public_id" class="stats-app-row">
                <div><b>{{ a.app_name }}</b><small class="console-mono">{{ a.app_public_id }}</small></div>
                <div class="stats-app-row__numbers"><strong>{{ money(a.paid_amount) }}</strong><small>{{ a.paid_count }} 笔</small></div>
              </div>
            </template>
            <div v-else class="console-empty console-empty--small"><strong>暂无应用数据</strong><span>成功收款产生后会出现在这里。</span></div>
          </section>
        </div>
      </template>

      <div v-else-if="!loading && loadFailed" class="console-empty stats-state">
        <strong>经营统计加载失败</strong>
        <span>请检查网络或稍后重试。</span>
        <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
      </div>
      <div v-else-if="!loading" class="console-empty stats-state">
        <strong>暂无统计数据</strong>
        <span>当前条件下还没有可展示的经营数据。</span>
      </div>
    </div>

    <el-drawer
      v-model="qrDetail.visible"
      :title="qrDetail.row ? `收款二维码 · ${qrDetail.row.qrcode_name}` : '收款二维码'"
      size="min(560px, 92vw)"
    >
      <template v-if="qrDetail.row">
        <div class="qr-detail__head">
          <code class="console-mono">{{ qrDetail.row.qrcode_public_id }}</code>
          <el-tag :type="qrStatusTagType(qrDetail.row.qrcode_status)" size="small" effect="plain">{{ qrStatusLabel(qrDetail.row.qrcode_status) }}</el-tag>
          <span class="console-muted">{{ channelName(qrDetail.row.channel) }}</span>
        </div>
        <div class="qr-detail__metrics">
          <div><span>成功收款</span><b>{{ money(qrDetail.row.paid_amount) }}</b><small>{{ qrDetail.row.paid_count }} 笔</small></div>
          <div><span>净收款</span><b>{{ money(qrDetail.row.net_amount) }}</b><small>客单价 {{ money(qrDetail.row.average_ticket) }}</small></div>
          <div><span>已退款</span><b>{{ money(qrDetail.row.refund_amount) }}</b><small>{{ qrDetail.row.refund_count }} 笔</small></div>
          <div><span>金额占比</span><b>{{ (qrDetail.row.share_bps / 100).toFixed(1) }}%</b><small>当前统计范围</small></div>
        </div>
        <section class="qr-detail__section">
          <h4>每日成功收款趋势</h4>
          <div class="qr-detail__trend">
            <i
              v-for="(v, i) in qrDetail.row.trend"
              :key="i"
              :title="`${data?.daily?.[i]?.date || ''}：${money(v)}`"
              :style="{ height: Math.max(3, v / detailTrendMax * 120) + 'px' }"
            ></i>
          </div>
          <div class="qr-detail__axis"><span>{{ data?.range?.from }}</span><span>{{ data?.range?.to }}</span></div>
        </section>
        <section class="qr-detail__section">
          <div class="qr-detail__section-head">
            <h4>最近订单</h4>
            <el-button link type="primary" @click="viewQrOrders(qrDetail.row.qrcode_public_id)">查看全部订单 →</el-button>
          </div>
          <div v-if="qrDetail.loading" class="console-muted">正在加载最近订单…</div>
          <div v-else-if="qrDetail.error" class="console-muted">{{ qrDetail.error }}</div>
          <el-table v-else :data="qrDetail.items" size="small" empty-text="当前范围内暂无订单">
            <el-table-column label="商户订单号" min-width="150">
              <template #default="{ row }"><span class="console-mono">{{ row.merchant_order_no }}</span></template>
            </el-table-column>
            <el-table-column label="实付金额" width="95" align="right">
              <template #default="{ row }">{{ money(row.amount) }}</template>
            </el-table-column>
            <el-table-column label="状态" width="86">
              <template #default="{ row }"><el-tag :type="statusTagType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag></template>
            </el-table-column>
            <el-table-column label="支付时间" width="150">
              <template #default="{ row }">{{ dt(row.paid_at) }}</template>
            </el-table-column>
          </el-table>
        </section>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.stats-filter { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 14px 16px; }
.stats-filter__scope { margin-left: auto; color: var(--console-text-3); font-size: 12px; white-space: nowrap; }
.stats-filter__range { color: var(--console-text-3); font-size: 12px; white-space: nowrap; }
.stats-content { display: flex; min-height: 380px; flex-direction: column; gap: 16px; }
.stats-state { flex: 1; }
.stats-grid { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(280px, 0.62fr); gap: 16px; align-items: stretch; }
.stats-legend { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 14px; color: var(--console-text-3); font-size: 11px; }
.stats-legend i { display: inline-block; width: 8px; height: 8px; margin-right: 5px; border-radius: 2px; vertical-align: middle; }
.stats-legend i.paid { background: #2563eb; }
.stats-legend i.refund { background: #f59e0b; }
.stats-trend__plot { display: flex; gap: 12px; padding-top: 4px; }
.stats-trend__axis { display: flex; width: 62px; height: 218px; flex: 0 0 auto; flex-direction: column; justify-content: space-between; padding-bottom: 20px; color: var(--console-text-3); font-size: 10px; text-align: right; }
.stats-trend__bars { display: flex; flex: 1; align-items: stretch; gap: min(12px, 1.2vw); min-width: 0; height: 235px; padding-top: 8px; border-bottom: 1px solid var(--console-border); }
.stats-trend__column { position: relative; display: flex; min-width: 7px; flex: 1; flex-direction: column; align-items: center; justify-content: flex-end; height: 100%; }
.stats-trend__stack { display: flex; width: 100%; height: 195px; align-items: flex-end; justify-content: center; gap: 2px; }
.stats-trend__paid, .stats-trend__refund { min-height: 2px; border-radius: 2px 2px 0 0; transition: height 0.35s ease; }
.stats-trend__paid { width: min(18px, 44%); background: #2563eb; }
.stats-trend__refund { width: min(9px, 25%); background: #f59e0b; }
.stats-trend__zero { width: 36%; height: 2px; background: var(--console-border); }
.stats-trend__column > span { position: absolute; bottom: -21px; color: var(--console-text-3); font-size: 10px; white-space: nowrap; }
.stats-trend__metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--console-border); }
.stats-trend__metrics span { display: block; margin-bottom: 5px; color: var(--console-text-3); font-size: 11px; }
.stats-trend__metrics b { font-size: 18px; font-weight: 700; font-variant-numeric: tabular-nums; }
.stats-channel-row { margin-bottom: 20px; }
.stats-channel-row__head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 8px; font-size: 12px; }
.stats-channel-row__head span { font-weight: 600; }
.stats-channel-row__head i { display: inline-block; width: 8px; height: 8px; margin-right: 6px; border-radius: 2px; }
.stats-channel-row__head small { margin-left: 8px; color: var(--console-text-3); font-size: 11px; font-weight: 400; }
.stats-channel-row__head b { font-size: 14px; font-variant-numeric: tabular-nums; }
.stats-share-track { height: 6px; overflow: hidden; background: #e2e8f0; border-radius: 3px; }
.stats-share-track > div { height: 100%; border-radius: 3px; transition: width 0.35s ease; }
.stats-share-caption { margin-top: 4px; color: var(--console-text-3); font-size: 10px; text-align: right; }
.stats-channel-foot { display: flex; justify-content: space-between; padding-top: 12px; color: var(--console-text-3); font-size: 11px; border-top: 1px solid var(--console-border); }
.stats-lower { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.stats-status-row { display: flex; align-items: center; gap: 9px; margin-bottom: 14px; font-size: 12px; }
.stats-status-row:last-child { margin-bottom: 0; }
.stats-status-row .el-tag { width: 76px; justify-content: center; }
.stats-status-track { flex: 1; min-width: 30px; height: 6px; overflow: hidden; background: #e2e8f0; border-radius: 3px; }
.stats-status-fill { height: 100%; border-radius: 3px; background: #94a3b8; }
.stats-status-fill.ok { background: #2563eb; }
.stats-status-fill.warn { background: #f59e0b; }
.stats-status-fill.danger { background: #ef4444; }
.stats-status-row b { width: 46px; flex: 0 0 auto; font-weight: 600; text-align: right; }
.stats-status-row > span:last-child { width: 68px; flex: 0 0 auto; color: var(--console-text-3); font-variant-numeric: tabular-nums; text-align: right; }
.stats-app-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 0; border-bottom: 1px solid #eef2f7; }
.stats-app-row:last-child { border-bottom: 0; }
.stats-app-row b { display: block; font-size: 12px; font-weight: 600; }
.stats-app-row small { display: block; margin-top: 2px; color: var(--console-text-3); font-size: 10px; }
.stats-app-row__numbers { flex: 0 0 auto; text-align: right; }
.stats-app-row__numbers strong { display: block; font-size: 14px; font-weight: 700; font-variant-numeric: tabular-nums; }
.stats-qrcodes__head { flex-wrap: wrap; gap: 12px; }
.stats-qrcodes__tools { display: flex; flex-wrap: wrap; gap: 8px; }
.stats-qr-summary { display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 14px; }
.stats-qr-chip { padding: 5px 10px; border-radius: 999px; background: #eef4ff; color: #38527a; font-size: 12px; }
.stats-qr-chip b { color: #1d4ed8; }
.stats-qr-chip--other { background: #fff6e6; color: #8a5a12; }
.stats-qr-chip--other b { color: #a15c00; }
.stats-qr-table { width: 100%; cursor: pointer; }
.stats-qr-name { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-weight: 600; }
.stats-qr-sub { margin-top: 3px; color: var(--console-text-3); font-size: 11px; }
.stats-qr-sub code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.stats-qr-share { display: flex; align-items: center; gap: 8px; }
.stats-qr-share__track { flex: 1; height: 6px; overflow: hidden; border-radius: 3px; background: #e2e8f0; }
.stats-qr-share__track > div { height: 100%; border-radius: 3px; background: #2563eb; }
.stats-qr-share span { width: 42px; flex: 0 0 auto; color: var(--console-text-3); font-size: 11px; text-align: right; }
.stats-qr-spark { display: flex; height: 34px; align-items: flex-end; gap: 2px; }
.stats-qr-spark i { display: block; flex: 1; min-width: 2px; border-radius: 2px 2px 0 0; background: #60a5fa; }
.stats-qr-other { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-top: 14px; padding: 12px 14px; border: 1px dashed #e6cfaa; border-radius: 10px; background: #fffaf0; }
.stats-qr-other b { display: block; font-size: 12px; color: #8a5a12; }
.stats-qr-other span { display: block; margin-top: 2px; color: #9a7a46; font-size: 11px; }
.stats-qr-other__numbers { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; text-align: right; }
.stats-qr-other__numbers span { margin: 0; color: #7b6238; font-size: 12px; }
.stats-qr-other__numbers b { margin: 0; font-size: 15px; color: #8a5a12; }
.stats-qr-idle { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--console-border); }
.stats-qr-idle__toggle { display: inline-flex; align-items: center; gap: 10px; padding: 0; border: 0; background: none; color: var(--console-text-2); cursor: pointer; font: inherit; font-size: 12px; }
.stats-qr-idle__toggle span { color: var(--console-primary); }
.stats-qr-idle__list { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.stats-qr-idle__item { display: inline-flex; flex-direction: column; align-items: flex-start; gap: 2px; padding: 7px 10px; border: 1px solid var(--console-border); border-radius: 8px; background: #fff; color: var(--console-text); cursor: pointer; font: inherit; font-size: 12px; }
.stats-qr-idle__item:hover { border-color: var(--console-primary); }
.stats-qr-idle__item small { color: var(--console-text-3); font-size: 10px; }
.qr-detail__head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
.qr-detail__metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.qr-detail__metrics > div { padding: 12px; border: 1px solid var(--console-border); border-radius: 10px; background: #f8fafc; }
.qr-detail__metrics span { display: block; color: var(--console-text-3); font-size: 11px; }
.qr-detail__metrics b { display: block; margin-top: 4px; font-size: 20px; font-variant-numeric: tabular-nums; }
.qr-detail__metrics small { display: block; margin-top: 3px; color: var(--console-text-3); font-size: 11px; }
.qr-detail__section { margin-top: 22px; }
.qr-detail__section h4 { margin: 0 0 10px; font-size: 13px; }
.qr-detail__section-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.qr-detail__trend { display: flex; height: 126px; align-items: flex-end; gap: 3px; padding: 6px 4px 0; border-bottom: 1px solid var(--console-border); }
.qr-detail__trend i { display: block; flex: 1; min-width: 2px; border-radius: 2px 2px 0 0; background: #3b82f6; }
.qr-detail__axis { display: flex; justify-content: space-between; margin-top: 5px; color: var(--console-text-3); font-size: 10px; }
@media (max-width: 1150px) {
  .stats-grid, .stats-lower { grid-template-columns: 1fr; }
}
@media (max-width: 800px) {
  .stats-filter__scope { width: 100%; margin-left: 0; }
  .stats-filter__range { width: 100%; white-space: normal; }
  .stats-qrcodes__tools { width: 100%; }
  .stats-qrcodes__tools .el-input, .stats-qrcodes__tools .el-select { width: 100% !important; }
}
@media (max-width: 650px) {
  .stats-legend { display: none; }
  .stats-trend__axis { width: 44px; font-size: 9px; }
  .stats-trend__bars { gap: 2px; }
  .stats-trend__paid { width: 55%; }
  .stats-trend__refund { width: 30%; }
  .stats-trend__metrics { grid-template-columns: repeat(2, 1fr); }
}
</style>
