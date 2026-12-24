<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { fullDt, money, notifyStatus, paymentStatus, statusClass } from '../../utils/format'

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
  no_order: { label: '无可支付订单', tone: 'warn' },
  signature_invalid: { label: '验签失败', tone: 'danger' },
  timestamp_invalid: { label: '时间戳超出范围', tone: 'danger' },
  invalid_params: { label: '参数无效', tone: 'danger' },
  merchant_not_found: { label: '商户不存在', tone: 'danger' },
  invalid_request: { label: '请求格式无效', tone: 'danger' },
  payment_conflict: { label: '支付状态冲突', tone: 'warn' },
  error: { label: '处理异常', tone: 'danger' },
}

const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const page = ref(1)
const pageSize = 20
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
const apps = ref<any[]>([])
const filters = reactive({ outcome: '', app_id: '' as number | '', keyword: '' })
const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<any>(null)

function amountText(text: string) {
  const value = Number(text)
  return Number.isFinite(value) ? value.toFixed(2) : (text || '—')
}

function legacyChannelLabel(value: number | null | undefined) {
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
  return Math.max(
    0,
    s.total - s.accepted - s.no_order - s.signature_invalid - s.timestamp_invalid,
  )
}

function detailAlertTitle() {
  return detail.value?.success
    ? '平台已收到 appPush，并成功确认收款'
    : '平台已收到 appPush，但本次未成功'
}

function detailAlertDescription() {
  const d = detail.value
  if (!d) return ''
  if (d.success) {
    const status = d.notification
      ? (notifyStatus[d.notification.status] || d.notification.status)
      : '未创建通知任务'
    return `结果：${d.message}；后续商户通知：${status}`
  }
  return `处理结果：${outcomeMeta[d.outcome]?.label || d.outcome}；${d.message}`
}

async function load() {
  loading.value = true
  try {
    const res = (await http.get('/console/app-push', {
      params: {
        page: page.value,
        page_size: pageSize,
        outcome: filters.outcome || undefined,
        app_id: filters.app_id === '' ? undefined : filters.app_id,
        keyword: filters.keyword.trim() || undefined,
      },
    })) as any
    rows.value = res.items
    total.value = res.total
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    loading.value = false
  }
}

async function loadSummary() {
  try {
    summary.value = (await http.get('/console/app-push/summary', {
      params: { app_id: filters.app_id === '' ? undefined : filters.app_id },
    })) as unknown as Summary
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

async function loadApps() {
  try {
    const res = (await http.get('/console/apps')) as any
    apps.value = res.items || []
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

function search() {
  page.value = 1
  load()
  loadSummary()
}

function resetFilters() {
  filters.outcome = ''
  filters.app_id = ''
  filters.keyword = ''
  search()
}

async function openDetail(row: any) {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  try {
    detail.value = (await http.get(`/console/app-push/${row.id}`)) as any
  } catch (e) {
    ElMessage.error((e as Error).message)
    detailVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

onMounted(async () => {
  await Promise.all([loadApps(), loadSummary(), load()])
})
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <span class="eyebrow">AppPush monitor</span>
        <h1>AppPush 监控</h1>
        <p>查看移动 App 通过 /appPush 上报到平台的请求，以及验签、时间戳、订单匹配、支付确认和后续通知结果。这里只显示当前商户自己的记录。</p>
      </div>
    </div>
    <div class="callout info" style="margin-bottom:16px">
      <span>i</span>
      <div>只要 App 调用了 /appPush，平台都会留下记录，包括验签失败、时间戳过期和无支付订单。标记为红色的记录表示平台已收到请求，但本次未成功确认收款。</div>
    </div>

    <div class="push-summary">
      <div class="stat-card dark">
        <div class="label"><span>收到的请求</span><span>01</span></div>
        <div class="value">{{ summary.total }}</div>
        <div class="sub">当前商户 / 应用范围</div>
      </div>
      <div class="stat-card">
        <div class="label"><span>成功确认收款</span><span>02</span></div>
        <div class="value">{{ summary.accepted }}</div>
        <div class="sub">appPush 已确认支付单</div>
      </div>
      <div class="stat-card">
        <div class="label"><span>验签通过但无订单</span><span>03</span></div>
        <div class="value">{{ summary.no_order }}</div>
        <div class="sub">未匹配到可确认支付单</div>
      </div>
      <div class="stat-card">
        <div class="label"><span>验签 / 时间戳失败</span><span>04</span></div>
        <div class="value">{{ summary.signature_invalid + summary.timestamp_invalid }}</div>
        <div class="sub">签名或时间窗口校验未通过</div>
      </div>
      <div class="stat-card">
        <div class="label"><span>其他未成功</span><span>05</span></div>
        <div class="value">{{ otherFailures() }}</div>
        <div class="sub">参数、商户或处理异常</div>
      </div>
    </div>

    <section class="panel" style="margin-bottom:16px">
      <div class="toolbar">
        <select v-model="filters.outcome" class="field-select" style="width:180px">
          <option value="">全部处理结果</option>
          <option v-for="(item, key) in outcomeMeta" :key="key" :value="key">{{ item.label }}</option>
        </select>
        <select v-model="filters.app_id" class="field-select" style="width:180px">
          <option value="">全部应用</option>
          <option v-for="app in apps" :key="app.id" :value="app.id">{{ app.name }}</option>
        </select>
        <input
          v-model="filters.keyword"
          class="field-input"
          placeholder="旧接入号 mid / 支付单 / 商户订单号 / IP"
          style="width:285px"
          @keyup.enter="search"
        />
        <button class="btn btn-primary btn-sm" @click="search">查询</button>
        <button class="btn btn-ghost btn-sm" @click="resetFilters">重置</button>
        <span class="spacer"></span>
        <span class="muted" style="font-size:11px">最近收到：{{ summary.last_received_at ? fullDt(summary.last_received_at) : '暂无' }}</span>
      </div>
    </section>

    <section class="panel">
      <div class="toolbar">
        <span class="legend">当前商户 appPush 记录</span>
        <span class="spacer"></span>
        <span class="muted" style="font-size:11px">共 {{ total }} 条</span>
      </div>
      <div class="data-table-wrap">
        <table class="data-table" v-loading="loading" style="min-width:1040px">
          <thead>
            <tr>
              <th>平台收到时间</th>
              <th>应用 / 上报</th>
              <th>上报内容</th>
              <th>处理结果</th>
              <th>响应 / 说明</th>
              <th>命中支付单</th>
              <th>后续商户通知</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id">
              <td>
                <b style="font-size:12px">{{ fullDt(row.created_at) }}</b>
                <span class="cell-sub">{{ row.client_ip }} · {{ row.duration_ms }} ms</span>
              </td>
              <td>
                <b>{{ row.app_name }}</b>
                <span class="cell-sub">mid {{ row.mid || '—' }}</span>
              </td>
              <td>
                <b>{{ legacyChannelLabel(row.legacy_type) }} ¥{{ amountText(row.price_text) }}</b>
                <span class="cell-sub">{{ row.request_method }} · t={{ row.timestamp_text || '—' }}</span>
              </td>
              <td>
                <span class="tag" :class="outcomeMeta[row.outcome]?.tone || 'neutral'">
                  {{ outcomeMeta[row.outcome]?.label || row.outcome }}
                </span>
              </td>
              <td class="muted" style="max-width:210px">{{ row.message }}</td>
              <td>
                <b class="mono" style="font-size:11px">{{ row.payment_public_id || '—' }}</b>
                <span class="cell-sub">{{ row.merchant_order_no || '未匹配订单' }}</span>
              </td>
              <td>
                <template v-if="row.notification_job_id">
                  <span class="tag" :class="statusClass(row.notification_status)">
                    {{ notifyStatus[row.notification_status] || row.notification_status }}
                  </span>
                  <span class="cell-sub">第 {{ row.notification_attempts }} 次尝试</span>
                </template>
                <span v-else-if="row.success" class="muted">未配置通知地址</span>
                <span v-else class="muted">—</span>
              </td>
              <td style="text-align:right">
                <button class="btn btn-ghost btn-sm" @click="openDetail(row)">数据包</button>
              </td>
            </tr>
            <tr v-if="!loading && !rows.length">
              <td colspan="8">
                <div class="empty">
                  <strong>暂无 appPush 记录</strong>
                  移动 App 调用 /appPush 后，无论成功还是失败都会出现在这里。
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="total > pageSize" class="pager">
        <el-pagination
          background
          layout="prev, pager, next"
          :total="total"
          :page-size="pageSize"
          :current-page="page"
          @current-change="(p: number) => { page = p; load() }"
        />
      </div>
    </section>

    <el-drawer v-model="detailVisible" title="AppPush 请求数据包与处理过程" size="78%" destroy-on-close>
      <div v-loading="detailLoading" class="detail-wrap">
        <template v-if="detail">
          <el-alert
            :type="detail.success ? 'success' : 'error'"
            :closable="false"
            show-icon
            :title="detailAlertTitle()"
            :description="detailAlertDescription()"
          />
          <div class="detail-head">
            <div>
              <h3>#{{ detail.id }} · mid {{ detail.mid || '—' }}</h3>
              <span class="muted">{{ fullDt(detail.created_at) }} · {{ detail.request_method }} {{ detail.request.url }}</span>
            </div>
            <span class="tag" :class="outcomeMeta[detail.outcome]?.tone || 'neutral'">
              {{ outcomeMeta[detail.outcome]?.label || detail.outcome }}
            </span>
          </div>

          <el-descriptions :column="3" border size="small" class="detail-desc">
            <el-descriptions-item label="接收方式">{{ detail.request.method }} · HTTP 200</el-descriptions-item>
            <el-descriptions-item label="来源 IP">{{ detail.client_ip || '—' }}</el-descriptions-item>
            <el-descriptions-item label="处理耗时">{{ detail.duration_ms }} ms</el-descriptions-item>
            <el-descriptions-item label="应用">{{ detail.app_name }}</el-descriptions-item>
            <el-descriptions-item label="上报渠道">{{ legacyChannelLabel(detail.legacy_type) }}（type={{ detail.legacy_type ?? '—' }}）</el-descriptions-item>
            <el-descriptions-item label="上报金额">¥{{ amountText(detail.price_text) }}</el-descriptions-item>
            <el-descriptions-item label="上报时间戳 t">{{ detail.timestamp_text || '—' }}</el-descriptions-item>
            <el-descriptions-item label="响应码">{{ detail.response_code }}</el-descriptions-item>
            <el-descriptions-item label="处理结果">{{ detail.message }}</el-descriptions-item>
            <el-descriptions-item label="命中支付单" :span="3">
              <template v-if="detail.payment">
                {{ detail.payment.public_id }} / 平台订单 {{ detail.payment.order_no }} / 商户订单 {{ detail.payment.merchant_order_no }}
                · <span class="tag" :class="statusClass(detail.payment.status)">{{ paymentStatus[detail.payment.status] || detail.payment.status }}</span>
                · 回调确认：{{ detail.payment.notify_acknowledged ? '已确认' : '未确认' }}
              </template>
              <span v-else>未匹配到进行中的支付单</span>
            </el-descriptions-item>
          </el-descriptions>

          <div class="packet-card">
            <h4>请求数据包</h4>
            <div class="packet-meta">
              <span class="tag neutral plain">{{ detail.request.method }}</span>
              <code class="mono wrap">{{ detail.request.url }}</code>
            </div>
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
            <p class="muted small">旧版 AppPush 协议业务失败也返回 HTTP 200，请以响应体 <span class="mono">code</span> 和 <span class="mono">msg</span> 判断是否成功。</p>
          </div>

          <div v-if="detail.payment" class="packet-card">
            <h4>确认后的支付事实</h4>
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="支付状态">
                <span class="tag" :class="statusClass(detail.payment.status)">{{ paymentStatus[detail.payment.status] || detail.payment.status }}</span>
              </el-descriptions-item>
              <el-descriptions-item label="金额">{{ money(detail.payment.amount) }} {{ detail.payment.currency }}</el-descriptions-item>
              <el-descriptions-item label="支付方式">{{ legacyChannelLabel(detail.payment.legacy_type) }}</el-descriptions-item>
              <el-descriptions-item label="支付时间">{{ fullDt(detail.payment.paid_at) }}</el-descriptions-item>
              <el-descriptions-item label="回调确认">{{ detail.payment.notify_acknowledged ? '已确认' : '尚未确认' }}</el-descriptions-item>
              <el-descriptions-item label="通知地址">{{ detail.payment.notify_url || '未配置' }}</el-descriptions-item>
            </el-descriptions>
          </div>

          <div v-if="detail.notification" class="packet-card">
            <h4>后续商户异步通知（由支付确认触发）</h4>
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="通知任务 #">{{ detail.notification.id }}</el-descriptions-item>
              <el-descriptions-item label="事件">{{ detail.notification.event_type }}</el-descriptions-item>
              <el-descriptions-item label="通知方式">{{ detail.notification.mode === 'legacy' ? '旧版 GET' : 'V1 Webhook' }}</el-descriptions-item>
              <el-descriptions-item label="当前状态">
                <span class="tag" :class="statusClass(detail.notification.status)">{{ notifyStatus[detail.notification.status] || detail.notification.status }}</span>
              </el-descriptions-item>
              <el-descriptions-item label="本轮尝试">{{ detail.notification.attempts }} 次</el-descriptions-item>
              <el-descriptions-item label="最近响应">{{ detail.notification.last_error || (detail.notification.last_http_status ? `HTTP ${detail.notification.last_http_status}` : '—') }}</el-descriptions-item>
            </el-descriptions>
            <div v-if="detail.notification_attempts?.length" class="attempt-summary">
              <div v-for="attempt in detail.notification_attempts" :key="attempt.id" class="attempt-row">
                <b>第 {{ attempt.attempt_no }} 次</b>
                <span>{{ fullDt(attempt.started_at) }} · {{ attempt.duration_ms }} ms</span>
                <span class="tag" :class="attempt.success ? 'ok' : 'danger'">{{ attempt.success ? '已成功确认' : '未确认' }}</span>
                <span class="mono">{{ attempt.response_status == null ? '无响应' : `HTTP ${attempt.response_status}` }}</span>
                <span class="muted">{{ attempt.error_message || '商户已确认' }}</span>
              </div>
            </div>
            <div style="margin-top:12px">
              <router-link to="/console/notifications" class="btn btn-ghost btn-sm" @click="detailVisible = false">查看全部通知记录</router-link>
            </div>
          </div>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.push-summary { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; margin-bottom:16px; }
.pager { display:flex; justify-content:center; padding:18px; border-top:1px solid var(--line); }
.detail-wrap { padding:0 4px 20px; }
.detail-head { display:flex; align-items:center; justify-content:space-between; gap:16px; margin:18px 0 12px; }
.detail-head h3 { margin:0 0 4px; font-size:18px; }
.detail-desc { margin-bottom:16px; }
.packet-card { border:1px solid var(--line); border-radius:10px; padding:16px; margin-top:14px; background:#fffdf8; }
.packet-card h4 { margin:0 0 12px; font-size:15px; }
.packet-meta { display:flex; align-items:flex-start; gap:8px; }
.packet-block { margin-top:12px; }
.packet-block label { display:block; margin-bottom:6px; font-size:12px; font-weight:700; color:#56665a; }
.packet-block pre { margin:0; padding:12px; border-radius:8px; background:#f6f8f5; color:#26352c; font-size:12px; line-height:1.65; overflow:auto; max-height:320px; white-space:pre-wrap; word-break:break-word; }
.attempt-summary { margin-top:12px; display:flex; flex-direction:column; gap:6px; }
.attempt-row { display:flex; align-items:center; gap:10px; flex-wrap:wrap; border-top:1px dashed var(--line); padding-top:8px; font-size:12px; }
.mono { font-family:Consolas,"SFMono-Regular",monospace; }
.wrap { word-break:break-all; }
.small { font-size:12px; }
@media(max-width:1100px){ .push-summary { grid-template-columns:repeat(2,minmax(0,1fr)); } }
@media(max-width:620px){ .push-summary { grid-template-columns:1fr; } }
</style>
