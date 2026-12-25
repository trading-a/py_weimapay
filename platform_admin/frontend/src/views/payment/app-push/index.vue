<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>AppPush 监控</h2>
        <p>监控移动 App 收款监控通过 /appPush 通知平台的过程和数据包：平台是否收到、验签与订单匹配是否成功、支付单是否确认，以及后续商户通知。</p>
      </div>
      <el-button type="primary" plain @click="router.push('/payment/app-push-protocol')">AppPush 协议说明</el-button>
    </div>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="只要 App 调用了 /appPush，平台都会留下记录，包括验签失败、时间戳过期和无支付订单。红色记录表示平台已经收到请求，但本次未成功确认收款。"
      style="margin-bottom: 14px"
    />

    <div class="summary-grid">
      <div class="summary-card"><span>平台收到的请求</span><strong>{{ summary.total }}</strong></div>
      <div class="summary-card success"><span>成功确认收款</span><strong>{{ summary.accepted }}</strong></div>
      <div class="summary-card warning"><span>验签通过但无订单</span><strong>{{ summary.no_order }}</strong></div>
      <div class="summary-card danger"><span>验签 / 时间戳失败</span><strong>{{ summary.signature_invalid + summary.timestamp_invalid }}</strong></div>
      <div class="summary-card"><span>其他未成功</span><strong>{{ summary.total - summary.accepted - summary.no_order - summary.signature_invalid - summary.timestamp_invalid }}</strong></div>
    </div>

    <div class="search-panel">
      <el-select v-model="filters.outcome" clearable placeholder="全部处理结果" style="width: 180px">
        <el-option v-for="(item, key) in outcomeMeta" :key="key" :label="item.label" :value="key" />
      </el-select>
      <el-input v-model="filters.keyword" clearable placeholder="旧接入号 mid / 支付单 / 商户订单号 / IP" style="width: 285px" @keyup.enter="search" />
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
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
      <span class="muted last-received">最近收到：{{ summary.last_received_at ? dateTime(summary.last_received_at) : '暂无' }}</span>
    </div>

    <div class="table-panel">
      <div class="toolbar"><span class="muted">共 {{ total }} 条 appPush 请求</span></div>
      <el-table :data="rows" v-loading="loading" row-key="id">
        <el-table-column label="平台收到时间" width="170">
          <template #default="{ row }">{{ dateTime(row.created_at) }}<div class="sub">{{ row.client_ip }} · {{ row.duration_ms }} ms</div></template>
        </el-table-column>
        <el-table-column label="App / 商户" min-width="160">
          <template #default="{ row }">{{ row.app_name }}<div class="sub">{{ row.merchant_name }} · mid {{ row.mid || '—' }}</div></template>
        </el-table-column>
        <el-table-column label="上报内容" min-width="145">
          <template #default="{ row }"><b>{{ channelTypeLabel(row.channel_type) }} ¥{{ cents(row.price_text) }}</b><div class="sub">{{ row.request_method }} · t={{ row.timestamp_text || '—' }}</div></template>
        </el-table-column>
        <el-table-column label="处理结果" width="135">
          <template #default="{ row }"><el-tag :type="outcomeMeta[row.outcome]?.type || 'info'">{{ outcomeMeta[row.outcome]?.label || row.outcome }}</el-tag></template>
        </el-table-column>
        <el-table-column label="响应 / 说明" min-width="190" show-overflow-tooltip>
          <template #default="{ row }"><span :class="{ 'danger-text': !row.success }">{{ row.message }}</span></template>
        </el-table-column>
        <el-table-column label="命中支付单" min-width="165">
          <template #default="{ row }">{{ row.payment_public_id || '—' }}<div class="sub">{{ row.merchant_order_no || '未匹配订单' }}</div></template>
        </el-table-column>
        <el-table-column label="后续商户通知" width="145">
          <template #default="{ row }">
            <template v-if="row.notification_job_id">
              <el-tag :type="tagType(row.notification_status)">{{ notifyStatus[row.notification_status] || row.notification_status }}</el-tag>
              <div class="sub">第 {{ row.notification_attempts }} 次重试</div>
            </template>
            <span v-else-if="row.success" class="muted">未配置通知地址</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" fixed="right">
          <template #default="{ row }"><el-button type="primary" link @click="openDetail(row)">数据包/过程</el-button></template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next" style="margin-top: 14px; justify-content: flex-end" @current-change="load" />
    </div>

    <el-drawer v-model="detailVisible" title="AppPush 请求数据包与处理过程" size="78%" destroy-on-close>
      <div v-loading="detailLoading" class="detail-wrap">
        <template v-if="detail">
          <el-alert
            :type="detail.success ? 'success' : 'error'"
            :closable="false"
            show-icon
            :title="detail.success ? '平台已收到 appPush，并成功确认收款' : '平台已收到 appPush，但本次未成功'"
            :description="detail.success ? `结果：${detail.message}；后续商户通知：${detail.notification ? (notifyStatus[detail.notification.status] || detail.notification.status) : '未创建通知任务'}` : `处理结果：${outcomeMeta[detail.outcome]?.label || detail.outcome}；${detail.message}`"
          />
          <div class="detail-head">
            <div><h3>#{{ detail.id }} · mid {{ detail.mid || '—' }}</h3><span class="muted">{{ dateTime(detail.created_at) }} · {{ detail.request_method }} {{ detail.request_url }}</span></div>
            <el-tag :type="outcomeMeta[detail.outcome]?.type || 'info'">{{ outcomeMeta[detail.outcome]?.label || detail.outcome }}</el-tag>
          </div>

          <el-descriptions :column="3" border size="small" class="detail-desc">
            <el-descriptions-item label="接收方式">{{ detail.request_method }} · HTTP 200</el-descriptions-item>
            <el-descriptions-item label="来源 IP">{{ detail.client_ip || '—' }}</el-descriptions-item>
            <el-descriptions-item label="处理耗时">{{ detail.duration_ms }} ms</el-descriptions-item>
            <el-descriptions-item label="应用 / 商户">{{ detail.app_name }} / {{ detail.merchant_name }}</el-descriptions-item>
            <el-descriptions-item label="上报渠道">{{ channelTypeLabel(detail.channel_type) }}（type={{ detail.channel_type ?? '—' }}）</el-descriptions-item>
            <el-descriptions-item label="上报金额">¥{{ cents(detail.price_text) }}</el-descriptions-item>
            <el-descriptions-item label="上报时间戳 t">{{ detail.timestamp_text || '—' }}</el-descriptions-item>
            <el-descriptions-item label="响应码">{{ detail.response_code }}</el-descriptions-item>
            <el-descriptions-item label="处理结果">{{ detail.message }}</el-descriptions-item>
            <el-descriptions-item label="命中支付单" :span="3">
              <template v-if="detail.payment">
                {{ detail.payment.public_id }} / 平台订单 {{ detail.payment.order_no }} / 商户订单 {{ detail.payment.merchant_order_no }}
                · <el-tag size="small" :type="tagType(detail.payment.status)">{{ detail.payment.status }}</el-tag>
                · 支付商户流水确认：{{ detail.payment.notify_acknowledged ? '已确认' : '未确认' }}
              </template>
              <span v-else>未匹配到进行中的支付单</span>
            </el-descriptions-item>
          </el-descriptions>

          <div class="packet-card">
            <h4>请求数据包</h4>
            <div class="packet-meta"><el-tag type="info">{{ detail.request.method }}</el-tag><code class="mono wrap">{{ detail.request.url }}</code></div>
            <div class="packet-block"><label>请求头</label><pre>{{ prettyJson(detail.request.headers) }}</pre></div>
            <div class="packet-block"><label>查询参数 / 表单参数</label><pre>{{ prettyJson(detail.request.params) }}</pre></div>
            <div class="packet-block">
              <label>原始请求体</label>
              <pre>{{ detail.request.body || '（GET 请求无请求体，参数在 URL 查询字符串中）' }}</pre>
            </div>
          </div>

          <div class="packet-card">
            <h4>平台响应</h4>
            <div class="packet-block"><label>HTTP 200 · 业务响应体</label><pre>{{ prettyJson(detail.response.body) }}</pre></div>
            <p class="muted small">AppPush 协议业务失败也返回 HTTP 200，请以响应体 <span class="mono">code</span> 和 <span class="mono">msg</span> 判断是否成功。</p>
          </div>

          <div v-if="detail.payment" class="packet-card">
            <h4>确认后的支付事实</h4>
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="支付状态">{{ detail.payment.status }}</el-descriptions-item>
              <el-descriptions-item label="金额">¥{{ (detail.payment.amount / 100).toFixed(2) }} {{ detail.payment.currency }}</el-descriptions-item>
              <el-descriptions-item label="下单金额">¥{{ ((detail.payment.order_amount || 0) / 100).toFixed(2) }}</el-descriptions-item>
              <el-descriptions-item label="收款二维码">{{ detail.payment.qrcode_name || '—' }}<div v-if="detail.payment.qrcode_public_id" class="muted small">{{ detail.payment.qrcode_public_id }}</div></el-descriptions-item>
              <el-descriptions-item label="支付方式">{{ channelTypeLabel(detail.payment.channel_type) }}</el-descriptions-item>
              <el-descriptions-item label="支付时间">{{ dateTime(detail.payment.paid_at) }}</el-descriptions-item>
              <el-descriptions-item label="商户通知确认">{{ detail.payment.notify_acknowledged ? '已确认' : '尚未确认' }}</el-descriptions-item>
              <el-descriptions-item label="通知地址">{{ detail.payment.notify_url || '未配置' }}</el-descriptions-item>
            </el-descriptions>
          </div>

          <div v-if="detail.notification" class="packet-card">
            <h4>后续商户异步通知（由支付确认触发）</h4>
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="通知任务 #">{{ detail.notification.id }}</el-descriptions-item>
              <el-descriptions-item label="事件">{{ detail.notification.event_type }}</el-descriptions-item>
              <el-descriptions-item label="当前状态"><el-tag :type="tagType(detail.notification.status)">{{ notifyStatus[detail.notification.status] || detail.notification.status }}</el-tag></el-descriptions-item>
              <el-descriptions-item label="本轮尝试">{{ detail.notification.attempts }} 次</el-descriptions-item>
              <el-descriptions-item label="最近响应">{{ detail.notification.last_error || (detail.notification.last_http_status ? `HTTP ${detail.notification.last_http_status}` : '—') }}</el-descriptions-item>
            </el-descriptions>
            <div v-if="detail.notification_attempts?.length" class="attempt-summary">
              <div v-for="attempt in detail.notification_attempts" :key="attempt.id" class="attempt-row">
                <b>第 {{ attempt.attempt_no }} 次</b><span>{{ dateTime(attempt.started_at) }} · {{ attempt.duration_ms }} ms</span>
                <el-tag size="small" :type="attempt.success ? 'success' : 'danger'">{{ attempt.success ? '已成功确认' : '未确认' }}</el-tag>
                <span class="mono">{{ attempt.response_status == null ? '无响应' : `HTTP ${attempt.response_status}` }}</span>
                <span class="muted">{{ attempt.error_message || '商户已确认' }}</span>
              </div>
            </div>
            <div style="margin-top:12px"><el-button type="primary" link @click="openNotificationMonitor">打开异步通知监控，查看每次投递的请求/响应包</el-button></div>
          </div>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import { dateTime, notifyStatus, tagType } from '@/utils/payment'
import BusinessScopeFilter from '@/components/BusinessScopeFilter.vue'
import { useBusinessScope } from '@/composables/useBusinessScope'

interface Summary { total: number; accepted: number; signature_invalid: number; timestamp_invalid: number; no_order: number; invalid_params: number; invalid_request: number; merchant_not_found: number; payment_conflict: number; error: number; last_received_at: string | null }
interface OutcomeMeta { label: string; type: string }
const outcomeMeta: Record<string, OutcomeMeta> = {
  accepted: { label: '成功确认收款', type: 'success' },
  no_order: { label: '无可支付订单', type: 'warning' },
  signature_invalid: { label: '验签失败', type: 'danger' },
  timestamp_invalid: { label: '时间戳超出范围', type: 'danger' },
  invalid_params: { label: '参数无效', type: 'danger' },
  merchant_not_found: { label: '商户不存在', type: 'danger' },
  invalid_request: { label: '请求格式无效', type: 'danger' },
  payment_conflict: { label: '支付状态冲突', type: 'warning' },
  error: { label: '处理异常', type: 'danger' },
}
const router = useRouter()
const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const page = ref(1)
const pageSize = 20
const summary = ref<Summary>({ total: 0, accepted: 0, signature_invalid: 0, timestamp_invalid: 0, no_order: 0, invalid_params: 0, invalid_request: 0, merchant_not_found: 0, payment_conflict: 0, error: 0, last_received_at: null })
const filters = reactive({ outcome: '', keyword: '' })
const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<any>(null)

function cents(text: string) {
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
async function load() {
  loading.value = true
  try {
    const res = await http.get<any>('/payment-admin/app-push', {
      params: { page: page.value, page_size: pageSize, outcome: filters.outcome || undefined, keyword: filters.keyword.trim() || undefined, ...scope.scopeParams.value },
    })
    rows.value = res.items; total.value = res.total
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
async function loadSummary() {
  try {
    summary.value = await http.get<Summary>('/payment-admin/app-push/summary', { params: { ...scope.scopeParams.value } })
  } catch (e) { ElMessage.error((e as Error).message) }
}
function search() { page.value = 1; load(); loadSummary() }
function resetFilters() { filters.outcome = ''; filters.keyword = ''; search() }
async function openDetail(row: any) {
  detailVisible.value = true; detailLoading.value = true; detail.value = null
  try { detail.value = await http.get<any>(`/payment-admin/app-push/${row.id}`) }
  catch (e) { ElMessage.error((e as Error).message); detailVisible.value = false }
  finally { detailLoading.value = false }
}
function openNotificationMonitor() { detailVisible.value = false; router.push('/payment/notifications') }
const scope = useBusinessScope(async () => { await Promise.all([loadSummary(), load()]) })
</script>

<style scoped>
.summary-grid { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; margin-bottom:14px; }
.summary-card { background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:14px 16px; display:flex; flex-direction:column; gap:7px; }
.summary-card span { color:var(--muted); font-size:12px; }
.summary-card strong { font-size:25px; color:#26352c; }
.summary-card.success strong { color:#2c8b57; }
.summary-card.warning strong { color:#b37820; }
.summary-card.danger strong { color:#b64a3c; }
.last-received { margin-left:auto; font-size:12px; }
.detail-wrap { padding:0 4px 20px; }
.detail-head { display:flex; align-items:center; justify-content:space-between; margin:18px 0 12px; }
.detail-head h3 { margin:0 0 4px; font-size:18px; }
.detail-desc { margin-bottom:16px; }
.packet-card { border:1px solid var(--border); border-radius:8px; padding:16px; margin-top:14px; background:#fff; }
.packet-card h4 { margin:0 0 12px; font-size:15px; }
.packet-meta { display:flex; align-items:flex-start; gap:8px; }
.packet-block { margin-top:12px; }
.packet-block label { display:block; margin-bottom:6px; font-size:12px; font-weight:700; color:#56665a; }
.packet-block pre { margin:0; padding:12px; border-radius:6px; background:#f6f8f5; color:#26352c; font-size:12px; line-height:1.65; overflow:auto; max-height:320px; white-space:pre-wrap; word-break:break-word; }
.attempt-summary { margin-top:12px; display:flex; flex-direction:column; gap:6px; }
.attempt-row { display:flex; align-items:center; gap:10px; flex-wrap:wrap; border-top:1px dashed var(--border); padding-top:8px; font-size:12px; }
.mono { font-family:Consolas,"SFMono-Regular",monospace; }
.wrap { word-break:break-all; }
.small { font-size:12px; }
.sub { font-size:11px; color:#939c96; margin-top:3px; }
.danger-text { color:#b94b3e; }
</style>
