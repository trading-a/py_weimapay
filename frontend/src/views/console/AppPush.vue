<script setup lang="ts">
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import ConsolePagination from '../../components/ConsolePagination.vue'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { eventLabel, fullDt, money, notifyStatus, paymentStatus, statusTagType } from '../../utils/format'

interface Summary {
  total: number
  accepted: number
  signature_invalid: number
  timestamp_invalid: number
  no_order: number
  invalid_params: number
  invalid_request: number
  merchant_not_found: number
  payment_conflict: number
  error: number
  last_received_at: string | null
}

interface OutcomeMeta {
  label: string
  tone: 'ok' | 'warn' | 'danger' | 'neutral'
}

const outcomeMeta: Record<string, OutcomeMeta> = {
  accepted: { label: '成功确认收款', tone: 'ok' },
  no_order: { label: '未匹配到待付款订单', tone: 'warn' },
  signature_invalid: { label: '签名校验未通过', tone: 'danger' },
  timestamp_invalid: { label: '上报时间超出范围', tone: 'danger' },
  invalid_params: { label: '参数不完整', tone: 'danger' },
  merchant_not_found: { label: '商户不存在', tone: 'danger' },
  invalid_request: { label: '请求格式不正确', tone: 'danger' },
  payment_conflict: { label: '订单状态不匹配', tone: 'warn' },
  error: { label: '处理异常', tone: 'danger' },
}

const outcomeHints: Record<string, string> = {
  no_order: '请核对上报的金额、支付方式是否与待付款订单一致',
  signature_invalid: '请重新打开监控端配置，确认手机使用的是当前应用的配置',
  timestamp_invalid: '请校准挂机手机的系统时间并保持联网',
  invalid_params: '请使用官方监控端，并重新扫码配置',
  invalid_request: '请使用官方监控端，并重新扫码配置',
  merchant_not_found: '请重新打开监控端配置，确认配置属于当前商户',
  payment_conflict: '该订单可能已支付或已关闭，请查询订单状态',
  error: '请稍后重试；如持续失败请联系支持',
}

function outcomeHint(outcome: string) {
  return outcomeHints[outcome] || ''
}

function outcomeTagType(outcome: string): 'success' | 'warning' | 'danger' | 'info' {
  const tone = outcomeMeta[outcome]?.tone
  if (tone === 'ok') return 'success'
  if (tone === 'warn') return 'warning'
  if (tone === 'danger') return 'danger'
  return 'info'
}

const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(true)
const loaded = ref(false)
const loadFailed = ref(false)
const page = ref(1)
const pageSize = ref(20)
const summaryLoading = ref(true)
const summaryLoaded = ref(false)
const summaryFailed = ref(false)
const summary = ref<Summary>({
  total: 0,
  accepted: 0,
  signature_invalid: 0,
  timestamp_invalid: 0,
  no_order: 0,
  invalid_params: 0,
  invalid_request: 0,
  merchant_not_found: 0,
  payment_conflict: 0,
  error: 0,
  last_received_at: null,
})
const filters = reactive({ outcome: '', keyword: '' })
const detailVisible = ref(false)
const detailLoading = ref(false)
const detailLoadFailed = ref(false)
const detail = ref<any>(null)
const detailRow = ref<any>(null)
let listSeq = 0
let summarySeq = 0

function amountText(text: string) {
  const value = Number(text)
  return Number.isFinite(value) ? value.toFixed(2) : (text || '—')
}

function channelTypeLabel(value: number | null | undefined) {
  return ({ 1: '微信支付', 2: '支付宝', 4: 'QQ 钱包' } as Record<number, string>)[Number(value)] || '未知渠道'
}

function prettyJson(value: unknown): string {
  if (value === null || value === undefined || value === '') return ''
  if (typeof value === 'string') {
    try { return JSON.stringify(JSON.parse(value), null, 2) } catch { return value }
  }
  try { return JSON.stringify(value, null, 2) } catch { return String(value) }
}

function otherFailures() {
  const s = summary.value
  return Math.max(0, s.total - s.accepted - s.no_order - s.signature_invalid - s.timestamp_invalid)
}

function detailAlertTitle() {
  return detail.value?.success
    ? '已收到监控端上报，并成功确认收款'
    : '已收到监控端上报，但本次未成功'
}

function detailAlertDescription() {
  const d = detail.value
  if (!d) return ''
  if (d.success) {
    const status = d.notification
      ? (notifyStatus[d.notification.status] || d.notification.status)
      : '没有后续通知'
    return `处理结果：${d.message}；后续通知：${status}`
  }
  return `处理结果：${outcomeMeta[d.outcome]?.label || d.outcome}；${d.message}`
}

async function load() {
  const seq = ++listSeq
  loading.value = true
  loadFailed.value = false
  try {
    const res = (await http.get('/console/app-push', {
      params: {
        page: page.value,
        page_size: pageSize.value,
        outcome: filters.outcome || undefined,
        ...scope.scopeParams,
        keyword: filters.keyword.trim() || undefined,
      },
    })) as any
    if (seq !== listSeq) return
    rows.value = res.items || []
    total.value = res.total || 0
    loaded.value = true
  } catch (e) {
    if (seq !== listSeq) return
    if (!loaded.value) loadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    if (seq === listSeq) loading.value = false
  }
}

async function loadSummary() {
  const seq = ++summarySeq
  summaryLoading.value = true
  summaryFailed.value = false
  try {
    const res = await http.get('/console/app-push/summary', {
      params: { ...scope.scopeParams },
    }) as unknown as Summary
    if (seq !== summarySeq) return
    summary.value = res
    summaryLoaded.value = true
  } catch (e) {
    if (seq !== summarySeq) return
    if (!summaryLoaded.value) summaryFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    if (seq === summarySeq) summaryLoading.value = false
  }
}

function search() {
  page.value = 1
  void load()
  void loadSummary()
}

function resetFilters() {
  filters.outcome = ''
  filters.keyword = ''
  search()
}

function changePage() {
  void load()
}

async function openDetail(row: any) {
  detailVisible.value = true
  detailLoading.value = true
  detailLoadFailed.value = false
  detail.value = null
  detailRow.value = row
  try {
    detail.value = (await http.get(`/console/app-push/${row.id}`)) as any
  } catch (e) {
    detailLoadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    detailLoading.value = false
  }
}

function retryDetail() {
  if (detailRow.value) void openDetail(detailRow.value)
}

const scope = useScopedLoader(async () => {
  page.value = 1
  await Promise.all([loadSummary(), load()])
})
</script>

<template>
  <div class="console-page">
    <ConsolePageHeader
      title="到账监控"
      :description="`当前范围：${scope.scopeLabel}。查看收款监控端上报、支付确认和后续通知结果。`"
    />
    <el-alert
      class="console-alert"
      type="info"
      :closable="false"
      show-icon
      title="监控端每次上报都会留下记录。标记为红色的记录表示收到了上报，但本次没有成功确认收款；打开详情可以核对原因和后续通知。"
    />

    <form class="console-search-panel" @submit.prevent="search">
      <div class="console-search-fields">
        <el-select v-model="filters.outcome" clearable placeholder="全部处理结果" style="width: 200px" @change="search">
          <el-option v-for="(item, key) in outcomeMeta" :key="key" :label="item.label" :value="key" />
        </el-select>
        <el-input
          v-model="filters.keyword"
          class="console-search-keyword"
          clearable
          placeholder="接入号、支付单或商户订单号"
          @clear="search"
          @keyup.enter="search"
        />
      </div>
      <div class="console-search-actions">
        <el-button type="primary" native-type="submit">查询</el-button>
        <el-button @click="resetFilters">重置</el-button>
      </div>
      <span class="console-search-note">{{ loading && !loaded ? '正在加载…' : `共 ${total} 条` }}</span>
    </form>

    <div v-if="summaryFailed && !summaryLoaded" class="console-card monitor-summary-state">
      <div class="console-empty console-empty--small">
        <strong>统计数据加载失败</strong>
        <span>列表数据不受影响，可以单独重新加载统计。</span>
        <el-button type="primary" plain size="small" @click="loadSummary">重新加载统计</el-button>
      </div>
    </div>
    <section
      v-else
      v-loading="summaryLoading"
      element-loading-text="正在加载收款统计…"
      class="console-metrics console-metrics--five"
      :class="{ 'monitor-metrics--pending': !summaryLoaded }"
    >
      <template v-if="summaryLoaded">
        <div class="console-metric console-metric--primary">
          <div class="console-metric__label">收到的上报</div>
          <div class="console-metric__value">{{ summary.total }}</div>
          <div class="console-metric__sub">{{ scope.scopeLabel }}</div>
        </div>
        <div class="console-metric">
          <div class="console-metric__label">成功确认收款</div>
          <div class="console-metric__value">{{ summary.accepted }}</div>
          <div class="console-metric__sub">已关联支付单并确认收款</div>
        </div>
        <div class="console-metric console-metric--warning">
          <div class="console-metric__label">未匹配订单</div>
          <div class="console-metric__value">{{ summary.no_order }}</div>
          <div class="console-metric__sub">没有找到可确认的支付单</div>
        </div>
        <div class="console-metric">
          <div class="console-metric__label">信息校验未通过</div>
          <div class="console-metric__value">{{ summary.signature_invalid + summary.timestamp_invalid }}</div>
          <div class="console-metric__sub">签名、时间或参数有误</div>
        </div>
        <div class="console-metric">
          <div class="console-metric__label">其他异常</div>
          <div class="console-metric__value">{{ otherFailures() }}</div>
          <div class="console-metric__sub">参数、商户或处理异常</div>
        </div>
      </template>
    </section>

    <section class="console-table-panel">
      <div class="console-table-toolbar">
        <div class="console-table-toolbar__left">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载上报记录…' : `共 ${total} 条上报记录` }}</span>
        </div>
        <div class="console-table-toolbar__right">
          <span class="console-table-meta">最近收到：{{ summaryLoaded && summary.last_received_at ? fullDt(summary.last_received_at) : (summaryLoading ? '正在加载…' : '暂无') }}</span>
        </div>
      </div>
      <el-table v-loading="loading" element-loading-text="正在加载到账监控记录…" :data="rows" row-key="id">
        <el-table-column label="收到时间" width="172">
          <template #default="{ row }"><b style="font-size: 12px; font-weight: 600">{{ fullDt(row.created_at) }}</b></template>
        </el-table-column>
        <el-table-column label="应用" min-width="125">
          <template #default="{ row }"><span style="font-weight: 600">{{ row.app_name }}</span></template>
        </el-table-column>
        <el-table-column label="上报金额与方式" min-width="160">
          <template #default="{ row }">
            <b>{{ channelTypeLabel(row.channel_type) }} ¥{{ amountText(row.price_text) }}</b>
            <span class="console-cell-sub">到账监控上报</span>
          </template>
        </el-table-column>
        <el-table-column label="处理结果" min-width="190">
          <template #default="{ row }">
            <el-tag :type="outcomeTagType(row.outcome)" size="small">{{ outcomeMeta[row.outcome]?.label || row.outcome }}</el-tag>
            <span v-if="row.outcome !== 'accepted' && outcomeHint(row.outcome)" class="console-cell-sub">{{ outcomeHint(row.outcome) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="关联订单" min-width="175">
          <template #default="{ row }">
            <span class="console-mono" style="font-size: 12px">{{ row.payment_public_id || '—' }}</span>
            <span class="console-cell-sub">{{ row.merchant_order_no || '未匹配订单' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="后续通知" min-width="140">
          <template #default="{ row }">
            <template v-if="row.notification_job_id">
              <el-tag :type="statusTagType(row.notification_status)" size="small">{{ notifyStatus[row.notification_status] || row.notification_status }}</el-tag>
              <span class="console-cell-sub">已发送 {{ row.notification_attempts }} 次</span>
            </template>
            <span v-else-if="row.success" class="console-muted">未配置通知地址</span>
            <span v-else class="console-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="94" fixed="right" align="center" class-name="console-table-actions">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">查看详情</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="loading" class="console-empty console-empty--small"></div>
          <div v-else-if="loadFailed" class="console-empty">
            <strong>到账监控记录加载失败</strong>
            <span>请检查网络或稍后重试。</span>
            <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
          </div>
          <div v-else class="console-empty">
            <strong>暂无到账监控记录</strong>
            <span>监控端上报后，无论成功还是失败都会出现在这里。</span>
          </div>
        </template>
      </el-table>
      <ConsolePagination v-if="loaded && !loadFailed" v-model:page="page" v-model:page-size="pageSize" :total="total" @change="changePage" />
    </section>

    <el-drawer
      v-model="detailVisible"
      title="到账监控详情"
      size="78%"
      class="console-drawer"
      destroy-on-close
    >
      <div v-loading="detailLoading" element-loading-text="正在加载上报详情…" class="monitor-detail">
        <div v-if="detailLoadFailed && !detail" class="console-empty">
          <strong>上报详情加载失败</strong>
          <span>请关闭后重试。</span>
          <el-button type="primary" plain size="small" @click="retryDetail">重新加载</el-button>
        </div>
        <template v-if="detail">
          <el-alert
            :type="detail.success ? 'success' : 'error'"
            :closable="false"
            show-icon
            :title="detailAlertTitle()"
            :description="detailAlertDescription()"
          />
          <div class="monitor-detail-head">
            <div>
              <h3>记录 #{{ detail.id }}</h3>
              <span class="console-muted">{{ fullDt(detail.created_at) }} · {{ detail.app_name }}</span>
            </div>
            <el-tag :type="outcomeTagType(detail.outcome)" size="small">{{ outcomeMeta[detail.outcome]?.label || detail.outcome }}</el-tag>
          </div>

          <el-descriptions :column="3" border size="small">
            <el-descriptions-item label="应用">{{ detail.app_name }}</el-descriptions-item>
            <el-descriptions-item label="上报渠道">{{ channelTypeLabel(detail.channel_type) }}</el-descriptions-item>
            <el-descriptions-item label="上报金额">¥{{ amountText(detail.price_text) }}</el-descriptions-item>
            <el-descriptions-item label="处理结果">
              <el-tag :type="outcomeTagType(detail.outcome)" size="small">{{ outcomeMeta[detail.outcome]?.label || detail.outcome }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="处理说明" :span="2">{{ detail.message }}</el-descriptions-item>
          </el-descriptions>
          <el-alert
            v-if="!detail.success && outcomeHint(detail.outcome)"
            class="console-alert"
            type="info"
            :closable="false"
            show-icon
            :title="outcomeHint(detail.outcome)"
          />

          <section v-if="detail.payment" class="console-card monitor-detail-card">
            <div class="console-card__head"><h3>关联支付单</h3></div>
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="支付单号" :span="3">{{ detail.payment.public_id }} / 平台订单 {{ detail.payment.order_no }} / 商户订单 {{ detail.payment.merchant_order_no }}</el-descriptions-item>
              <el-descriptions-item label="支付状态">
                <el-tag :type="statusTagType(detail.payment.status)" size="small">{{ paymentStatus[detail.payment.status] || detail.payment.status }}</el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="金额">{{ money(detail.payment.amount) }}{{ detail.payment.currency ? `（${detail.payment.currency === 'CNY' ? '人民币' : detail.payment.currency}）` : '' }}</el-descriptions-item>
              <el-descriptions-item label="支付方式">{{ channelTypeLabel(detail.payment.channel_type) }}</el-descriptions-item>
              <el-descriptions-item label="支付时间">{{ fullDt(detail.payment.paid_at) }}</el-descriptions-item>
              <el-descriptions-item label="通知确认">{{ detail.payment.notify_acknowledged ? '已确认' : '尚未确认' }}</el-descriptions-item>
              <el-descriptions-item label="通知地址">{{ detail.payment.notify_url || '未配置' }}</el-descriptions-item>
            </el-descriptions>
          </section>

          <section v-if="detail.notification" class="console-card monitor-detail-card">
            <div class="console-card__head"><h3>后续通知</h3></div>
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="通知编号">{{ detail.notification.id }}</el-descriptions-item>
              <el-descriptions-item label="事件">{{ eventLabel(detail.notification.event_type) }}</el-descriptions-item>
              <el-descriptions-item label="当前状态">
                <el-tag :type="statusTagType(detail.notification.status)" size="small">{{ notifyStatus[detail.notification.status] || detail.notification.status }}</el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="已发送">{{ detail.notification.attempts }} 次</el-descriptions-item>
              <el-descriptions-item label="最近响应">
                {{ detail.notification.last_error || (detail.notification.last_http_status ? `响应状态 ${detail.notification.last_http_status}` : '—') }}
              </el-descriptions-item>
            </el-descriptions>
            <div v-if="detail.notification_attempts?.length" class="monitor-attempts">
              <div v-for="attempt in detail.notification_attempts" :key="attempt.id" class="monitor-attempt-row">
                <b>第 {{ attempt.attempt_no }} 次</b>
                <span>{{ fullDt(attempt.started_at) }} · {{ attempt.duration_ms }} 毫秒</span>
                <el-tag :type="attempt.success ? 'success' : 'danger'" size="small">{{ attempt.success ? '已成功确认' : '未确认' }}</el-tag>
                <span class="console-mono">{{ attempt.response_status == null ? '无响应' : `响应状态 ${attempt.response_status}` }}</span>
                <span class="console-muted">{{ attempt.error_message || '商户已确认' }}</span>
              </div>
            </div>
            <div style="margin-top: 12px">
              <el-button @click="detailVisible = false">
                <router-link to="/console/notifications">查看全部通知记录</router-link>
              </el-button>
            </div>
          </section>

          <details class="console-card monitor-tech">
            <summary>技术详情与校验信息</summary>
            <div class="monitor-tech__body">
              <div class="monitor-packet-block">
                <label>校验与接收信息</label>
                <el-descriptions :column="3" border size="small">
                  <el-descriptions-item label="接入号">{{ detail.mid || '—' }}</el-descriptions-item>
                  <el-descriptions-item label="来源地址">{{ detail.client_ip || '—' }}</el-descriptions-item>
                  <el-descriptions-item label="处理耗时">{{ detail.duration_ms }} 毫秒</el-descriptions-item>
                  <el-descriptions-item label="接收方式">请求方法 {{ detail.request.method }} · 接收成功</el-descriptions-item>
                  <el-descriptions-item label="上报时间戳">{{ detail.timestamp_text || '—' }}</el-descriptions-item>
                  <el-descriptions-item label="响应码">{{ detail.response_code }}</el-descriptions-item>
                </el-descriptions>
              </div>
              <div class="monitor-packet-meta">
                <el-tag type="info" size="small" effect="plain">{{ detail.request.method }}</el-tag>
                <code class="console-mono monitor-wrap">{{ detail.request.url }}</code>
              </div>
              <div class="monitor-packet-block"><label>请求头</label><pre>{{ prettyJson(detail.request.headers) }}</pre></div>
              <div class="monitor-packet-block"><label>查询参数 / 表单参数</label><pre>{{ prettyJson(detail.request.params) }}</pre></div>
              <div class="monitor-packet-block">
                <label>原始请求体</label>
                <pre>{{ detail.request.body || '（无请求体，参数在请求地址的查询参数中）' }}</pre>
              </div>
              <div class="monitor-packet-block"><label>平台响应体</label><pre>{{ prettyJson(detail.response.body) }}</pre></div>
              <p class="console-muted monitor-small">到账监控的上报失败也可能返回成功状态码，请以响应内容中的结果码和说明判断是否成功。</p>
            </div>
          </details>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.monitor-summary-state { padding: 8px; }
.monitor-metrics--pending { min-height: 112px; }
.monitor-detail { display: flex; min-height: 240px; flex-direction: column; gap: 14px; }
.monitor-detail-head { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.monitor-detail-head h3 { margin: 0 0 4px; font-size: 16px; }
.monitor-detail-card { box-shadow: none; }
.monitor-detail-card .console-card__head { margin-bottom: 10px; }
.monitor-attempts { display: flex; flex-direction: column; gap: 6px; margin-top: 12px; }
.monitor-attempt-row { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; padding-top: 8px; border-top: 1px dashed var(--console-border); font-size: 12px; }
.monitor-tech > summary { cursor: pointer; color: var(--console-primary); font-size: 13px; font-weight: 600; }
.monitor-tech[open] > summary { margin-bottom: 13px; }
.monitor-tech__body { display: flex; flex-direction: column; gap: 12px; }
.monitor-packet-meta { display: flex; align-items: flex-start; gap: 8px; }
.monitor-packet-block label { display: block; margin-bottom: 6px; color: var(--console-text-2); font-size: 12px; font-weight: 600; }
.monitor-packet-block pre { max-height: 320px; margin: 0; padding: 12px; overflow: auto; color: var(--console-text-1); font-size: 12px; line-height: 1.65; white-space: pre-wrap; word-break: break-word; background: var(--console-panel-2); border-radius: 4px; }
.monitor-wrap { word-break: break-all; }
.monitor-small { font-size: 12px; }
</style>
