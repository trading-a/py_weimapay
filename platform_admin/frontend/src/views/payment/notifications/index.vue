<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>异步通知监控</h2>
        <p>监控支付 / 退款事件向商户通知地址（V1 Webhook 或旧版 GET）投递的过程、数据包和确认结果。</p>
      </div>
    </div>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="成功确认标准：旧版 GET 返回 HTTP 2xx 且正文去空白后严格等于 success；V1 Webhook 返回 HTTP 2xx。其他结果都会进入重试队列。"
      style="margin-bottom: 14px"
    />
    <div class="summary-grid">
      <div class="summary-card"><span>全部任务</span><strong>{{ summary.total }}</strong></div>
      <div class="summary-card success"><span>已成功确认</span><strong>{{ summary.delivered }}</strong></div>
      <div class="summary-card warning"><span>待重试 / 处理中</span><strong>{{ summary.retrying + summary.delivering }}</strong></div>
      <div class="summary-card danger"><span>重试耗尽</span><strong>{{ summary.failed }}</strong></div>
      <div class="summary-card"><span>待发送</span><strong>{{ summary.pending }}</strong></div>
    </div>

    <div class="search-panel">
      <el-select v-model="filters.status" clearable placeholder="全部状态" style="width: 130px">
        <el-option label="已成功确认" value="delivered" />
        <el-option label="待重试" value="retrying" />
        <el-option label="发送失败" value="failed" />
        <el-option label="待发送" value="pending" />
        <el-option label="发送中" value="delivering" />
      </el-select>
      <el-select v-model="filters.merchant_id" clearable filterable placeholder="全部商户" style="width: 180px">
        <el-option v-for="item in merchants" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
      <el-select v-model="filters.event_type" clearable placeholder="全部事件" style="width: 160px">
        <el-option label="支付成功" value="payment.succeeded" />
        <el-option label="退款成功" value="refund.succeeded" />
        <el-option label="退款失败" value="refund.failed" />
      </el-select>
      <el-select v-model="filters.mode" clearable placeholder="全部方式" style="width: 130px">
        <el-option label="V1 Webhook" value="v2" />
        <el-option label="旧版 GET" value="legacy" />
      </el-select>
      <el-input v-model="filters.keyword" clearable placeholder="事件ID / 支付单 / 商户订单号" style="width: 230px" @keyup.enter="search" />
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
    </div>

    <div class="table-panel">
      <div class="toolbar"><span class="muted">共 {{ total }} 条通知任务</span></div>
      <el-table :data="rows" v-loading="loading" row-key="id">
        <el-table-column label="事件" min-width="205">
          <template #default="{ row }">
            <b>{{ eventLabel(row.event_type) }}</b>
            <div class="sub mono">{{ row.event_id }}</div>
          </template>
        </el-table-column>
        <el-table-column label="商户 / 应用" min-width="150">
          <template #default="{ row }">
            {{ row.merchant_name }}
            <div class="sub">{{ row.app_name }}</div>
          </template>
        </el-table-column>
        <el-table-column label="支付单 / 商户订单" min-width="190">
          <template #default="{ row }">
            {{ row.payment_public_id || '—' }}
            <div class="sub">{{ row.merchant_order_no || '—' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="方式" width="105">
          <template #default="{ row }">{{ row.mode === 'legacy' ? '旧版 GET' : 'V1 Webhook' }}</template>
        </el-table-column>
        <el-table-column label="结果" width="110">
          <template #default="{ row }"><el-tag :type="jobTagType(row.status)">{{ jobStatusText(row.status) }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="attempts" label="本轮尝试" width="80" />
        <el-table-column label="最近响应" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.last_error || (row.last_http_status ? `HTTP ${row.last_http_status}` : '—') }}</template>
        </el-table-column>
        <el-table-column label="下次重试 / 确认时间" width="180">
          <template #default="{ row }">{{ dateTime(row.delivered_at || row.next_attempt_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openDetail(row)">投递过程</el-button>
            <el-button v-if="['failed', 'delivered'].includes(row.status)" type="primary" link @click="resend(row)">重发</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="prev, pager, next"
        style="margin-top: 14px; justify-content: flex-end"
        @current-change="load"
      />
    </div>

    <el-drawer v-model="detailVisible" title="异步通知投递详情" size="80%" destroy-on-close>
      <div v-loading="detailLoading" class="detail-wrap">
        <template v-if="detail">
          <el-alert
            v-if="detail.status === 'delivered'"
            type="success"
            :closable="false"
            show-icon
            title="商户已收到通知并成功确认"
            :description="`确认时间：${dateTime(detail.delivered_at)}，共 ${detail.attempts?.length || 0} 次已记录投递`"
          />
          <el-alert
            v-else-if="detail.status === 'failed'"
            type="error"
            :closable="false"
            show-icon
            title="通知重试次数已耗尽，商户尚未确认"
            :description="detail.last_error || '请检查商户回调地址、证书、防火墙和返回内容'"
          />
          <el-alert
            v-else-if="detail.status === 'delivering'"
            type="warning"
            :closable="false"
            show-icon
            title="worker 正在投递通知"
          />
          <el-alert
            v-else-if="detail.status === 'retrying'"
            type="warning"
            :closable="false"
            show-icon
            title="尚未成功确认，等待重试"
            :description="`下次重试：${dateTime(detail.next_attempt_at)}；最近失败：${detail.last_error || '—'}`"
          />
          <el-alert v-else type="info" :closable="false" show-icon title="通知等待 worker 投递" />

          <div class="detail-head">
            <div><h3>{{ eventLabel(detail.event_type) }}</h3><span class="mono muted">{{ detail.event_id }}</span></div>
            <div>
              <el-button v-if="['failed', 'delivered'].includes(detail.status)" type="primary" @click="resend(detail)">重新发送</el-button>
            </div>
          </div>

          <el-descriptions :column="3" border size="small" class="detail-desc">
            <el-descriptions-item label="商户">{{ detail.merchant_name }}</el-descriptions-item>
            <el-descriptions-item label="应用">{{ detail.app_name }}</el-descriptions-item>
            <el-descriptions-item label="投递方式">{{ detail.mode === 'legacy' ? '旧版 GET' : 'V1 Webhook' }}</el-descriptions-item>
            <el-descriptions-item label="支付单">{{ detail.payment_public_id || '—' }}</el-descriptions-item>
            <el-descriptions-item label="商户订单号">{{ detail.merchant_order_no || '—' }}</el-descriptions-item>
            <el-descriptions-item label="平台订单号">{{ detail.order_no || '—' }}</el-descriptions-item>
            <el-descriptions-item label="目标地址" :span="3"><span class="mono wrap">{{ detail.url }}</span></el-descriptions-item>
            <el-descriptions-item label="任务创建">{{ dateTime(detail.created_at) }}</el-descriptions-item>
            <el-descriptions-item label="最近尝试">{{ dateTime(detail.last_attempt_at) }}</el-descriptions-item>
            <el-descriptions-item label="成功确认">{{ dateTime(detail.delivered_at) }}</el-descriptions-item>
          </el-descriptions>

          <div v-if="!detail.attempts?.length" class="empty-attempt">
            <el-empty description="尚无投递尝试（历史任务或 worker 尚未领取），下面是待发送的原始请求包" :image-size="64" />
            <section class="attempt-card">
              <h4>待发送请求包</h4>
              <div class="packet-meta">
                <el-tag type="info">{{ detail.current_request.method }}</el-tag>
                <code class="mono wrap">{{ detail.current_request.url }}</code>
              </div>
              <div class="packet-block" v-if="detail.current_request.request_body">
                <label>请求体</label>
                <pre>{{ prettyJson(detail.current_request.request_body) }}</pre>
              </div>
            </section>
          </div>

          <div v-for="attempt in detail.attempts" :key="attempt.id" class="attempt-card">
            <div class="attempt-head">
              <div>
                <h4>第 {{ attempt.attempt_no }} 次实际投递</h4>
                <span class="muted">{{ dateTime(attempt.started_at) }} → {{ dateTime(attempt.finished_at) }} · {{ attempt.duration_ms }} ms</span>
              </div>
              <div class="attempt-result">
                <el-tag :type="attempt.success ? 'success' : 'danger'">{{ attempt.success ? '已成功确认' : attemptResultText(attempt) }}</el-tag>
                <el-tag type="info" effect="plain">{{ attempt.response_status == null ? '无 HTTP 响应' : `HTTP ${attempt.response_status}` }}</el-tag>
              </div>
            </div>
            <el-alert v-if="attempt.error_message" :type="attempt.success ? 'success' : 'error'" :closable="false" :title="attempt.error_message" show-icon />
            <div class="packet-block">
              <label>请求 · {{ attempt.request_method }}</label>
              <code class="mono wrap">{{ attempt.request_url }}</code>
              <p v-if="attempt.request_method === 'GET'" class="muted small">旧版 GET 的数据包在 URL 查询参数中；如包含 key 等敏感参数会显示为 REDACTED。</p>
              <el-collapse>
                <el-collapse-item title="请求头" name="request-headers">
                  <pre>{{ prettyJson(attempt.request_headers) }}</pre>
                </el-collapse-item>
                <el-collapse-item title="请求体" name="request-body">
                  <pre>{{ attempt.request_body ? prettyJson(attempt.request_body) : '（旧版 GET 无请求体，数据在 URL 查询参数中）' }}</pre>
                </el-collapse-item>
              </el-collapse>
            </div>
            <div class="packet-block">
              <label>商户响应</label>
              <el-collapse>
                <el-collapse-item title="响应头" name="response-headers">
                  <pre>{{ prettyJson(attempt.response_headers) }}</pre>
                </el-collapse-item>
                <el-collapse-item title="响应体" name="response-body">
                  <pre>{{ attempt.response_body ? prettyJson(attempt.response_body) : '（空响应体）' }}</pre>
                  <p v-if="attempt.response_body_truncated" class="muted small">响应体超过 4096 字符，仅保存前 4096 字符。</p>
                </el-collapse-item>
              </el-collapse>
            </div>
          </div>

          <el-divider />
          <div class="muted small">
            当前任务原始包：{{ detail.current_request.method }} <span class="mono">{{ detail.current_request.url }}</span>
            <span v-if="detail.current_request.request_body">；请求体见每次实际投递记录</span>
          </div>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { http } from '@/api/request'
import { dateTime } from '@/utils/payment'

interface Summary { total: number; pending: number; delivering: number; retrying: number; delivered: number; failed: number }
interface Attempt {
  id: number; attempt_no: number; started_at: string; finished_at: string; duration_ms: number
  request_method: string; request_url: string; request_headers: Record<string, string>; request_body: string
  response_status: number | null; response_headers: Record<string, string>; response_body: string
  response_body_truncated: boolean; success: boolean; error_message: string
}

const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const page = ref(1)
const pageSize = 20
const summary = ref<Summary>({ total: 0, pending: 0, delivering: 0, retrying: 0, delivered: 0, failed: 0 })
const merchants = ref<any[]>([])
const filters = reactive({ status: '', merchant_id: '' as number | '', event_type: '', mode: '', keyword: '' })
const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<any>(null)
const detailJobId = ref<number | null>(null)

const statusLabels: Record<string, string> = {
  pending: '待发送', delivering: '发送中', retrying: '待重试', delivered: '已成功确认', failed: '重试耗尽',
}
function jobStatusText(status: string) { return statusLabels[status] || status }
function jobTagType(status: string) {
  return ({ delivered: 'success', retrying: 'warning', delivering: 'warning', failed: 'danger', pending: 'info' } as Record<string, string>)[status] || 'info'
}
function eventLabel(type: string) {
  return ({ 'payment.succeeded': '支付成功', 'refund.succeeded': '退款成功', 'refund.failed': '退款失败' } as Record<string, string>)[type] || type
}
function prettyJson(value: unknown): string {
  if (value === null || value === undefined || value === '') return ''
  if (typeof value === 'string') {
    try { return JSON.stringify(JSON.parse(value), null, 2) } catch { return value }
  }
  try { return JSON.stringify(value, null, 2) } catch { return String(value) }
}
function attemptResultText(attempt: Attempt): string {
  if (attempt.response_status == null) return '未收到商户响应'
  if (attempt.response_status >= 200 && attempt.response_status < 300) return '已触达，但未确认'
  return '商户返回失败'
}

async function load() {
  loading.value = true
  try {
    const res = await http.get<any>('/payment-admin/notifications', {
      params: {
        page: page.value, page_size: pageSize,
        status: filters.status || undefined,
        merchant_id: filters.merchant_id === '' ? undefined : filters.merchant_id,
        event_type: filters.event_type || undefined,
        mode: filters.mode || undefined,
        keyword: filters.keyword.trim() || undefined,
      },
    })
    rows.value = res.items
    total.value = res.total
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
async function loadSummary() {
  try {
    summary.value = await http.get<Summary>('/payment-admin/notifications/summary', {
      params: { merchant_id: filters.merchant_id === '' ? undefined : filters.merchant_id },
    })
  } catch (e) { ElMessage.error((e as Error).message) }
}
async function loadMerchants() {
  try {
    const res = await http.get<any>('/payment-admin/merchants')
    merchants.value = res.items || []
  } catch (e) { ElMessage.error((e as Error).message) }
}
function search() { page.value = 1; load(); loadSummary() }
function resetFilters() {
  filters.status = ''; filters.merchant_id = ''; filters.event_type = ''; filters.mode = ''; filters.keyword = ''
  search()
}
async function loadDetail(jobId: number) {
  detailJobId.value = jobId
  detailLoading.value = true
  detailVisible.value = true
  try { detail.value = await http.get<any>(`/payment-admin/notifications/${jobId}`) }
  catch (e) { ElMessage.error((e as Error).message); detailVisible.value = false }
  finally { detailLoading.value = false }
}
async function openDetail(row: any) { await loadDetail(row.id) }
async function resend(row: any) {
  try {
    await ElMessageBox.confirm(`确认重新发送事件 ${row.event_id}？`, '重发通知', { type: 'warning' })
    await http.post(`/payment-admin/notifications/${row.id}/resend`)
    ElMessage.success('已重新排入通知队列')
    await load(); await loadSummary()
    if (detailVisible.value && detailJobId.value === row.id) await loadDetail(row.id)
  } catch (e: any) { if (e !== 'cancel' && e !== 'close') ElMessage.error(e?.message || '操作失败') }
}
onMounted(async () => { await Promise.all([loadMerchants(), loadSummary(), load()]) })
</script>

<style scoped>
.summary-grid { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; margin-bottom:14px; }
.summary-card { background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:14px 16px; display:flex; flex-direction:column; gap:7px; }
.summary-card span { color:var(--muted); font-size:12px; }
.summary-card strong { font-size:25px; color:#26352c; }
.summary-card.success strong { color:#2c8b57; }
.summary-card.warning strong { color:#b37820; }
.summary-card.danger strong { color:#b64a3c; }
.detail-wrap { padding:0 4px 20px; }
.detail-head { display:flex; align-items:center; justify-content:space-between; margin:18px 0 12px; }
.detail-head h3 { margin:0 0 4px; font-size:18px; }
.detail-desc { margin-bottom:18px; }
.empty-attempt { margin-top:14px; }
.attempt-card { border:1px solid var(--border); border-radius:8px; padding:16px; margin-top:14px; background:#fff; }
.attempt-head { display:flex; justify-content:space-between; align-items:flex-start; gap:12px; margin-bottom:10px; }
.attempt-head h4 { margin:0 0 5px; font-size:15px; }
.attempt-result { display:flex; align-items:center; gap:8px; flex-wrap:wrap; justify-content:flex-end; }
.packet-meta { display:flex; align-items:flex-start; gap:8px; margin-bottom:8px; }
.packet-block { margin-top:12px; }
.packet-block label { display:block; margin-bottom:6px; font-size:12px; font-weight:700; color:#56665a; }
.packet-block pre { margin:8px 0 0; padding:12px; border-radius:6px; background:#f6f8f5; color:#26352c; font-size:12px; line-height:1.65; overflow:auto; max-height:340px; white-space:pre-wrap; word-break:break-word; }
.mono { font-family:Consolas,"SFMono-Regular",monospace; }
.wrap { word-break:break-all; }
.small { font-size:12px; }
.sub { font-size:11px; color:#939c96; margin-top:3px; }
:deep(.el-collapse) { border-top:0; margin-top:4px; }
:deep(.el-collapse-item__header) { height:34px; font-size:12px; }
@media (max-width:900px) { .summary-grid { grid-template-columns:repeat(2,minmax(0,1fr)); } }
</style>
