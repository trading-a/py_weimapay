<script setup lang="ts">
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { eventLabel, fullDt, money, notifyStatus, paymentStatus, statusClass } from '../../utils/format'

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
const filters = reactive({ outcome: '', keyword: '' })
const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<any>(null)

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
  return Math.max(
    0,
    s.total - s.accepted - s.no_order - s.signature_invalid - s.timestamp_invalid,
  )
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
  loading.value = true
  try {
    const res = (await http.get('/console/app-push', {
      params: {
        page: page.value,
        page_size: pageSize,
        outcome: filters.outcome || undefined,
        ...scope.scopeParams,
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
      params: { ...scope.scopeParams },
    })) as unknown as Summary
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

const scope = useScopedLoader(async () => {
  await Promise.all([loadSummary(), load()])
})
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <span class="eyebrow">到账监控</span>
        <h1>到账监控</h1>
        <p>当前范围：{{ scope.scopeLabel }}。这里查看收款监控端上报、支付确认和后续通知结果。</p>
      </div>
    </div>
    <div class="callout info" style="margin-bottom:16px">
      <span>i</span>
      <div>监控端每次上报都会留下记录。标记为红色的记录表示收到了上报，但本次没有成功确认收款；展开“查看详情”可以核对原因和后续通知。</div>
    </div>

    <div class="push-summary">
      <div class="stat-card dark">
        <div class="label"><span>收到的上报</span><span>01</span></div>
        <div class="value">{{ summary.total }}</div>
        <div class="sub">{{ scope.scopeLabel }}</div>
      </div>
      <div class="stat-card">
        <div class="label"><span>成功确认收款</span><span>02</span></div>
        <div class="value">{{ summary.accepted }}</div>
        <div class="sub">已关联支付单并确认收款</div>
      </div>
      <div class="stat-card">
        <div class="label"><span>未匹配订单</span><span>03</span></div>
        <div class="value">{{ summary.no_order }}</div>
        <div class="sub">没有找到可确认的支付单</div>
      </div>
      <div class="stat-card">
        <div class="label"><span>信息校验未通过</span><span>04</span></div>
        <div class="value">{{ summary.signature_invalid + summary.timestamp_invalid }}</div>
        <div class="sub">签名、时间或参数有误</div>
      </div>
      <div class="stat-card">
        <div class="label"><span>其他异常</span><span>05</span></div>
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
        <input
          v-model="filters.keyword"
          class="field-input"
          placeholder="接入号 / 支付单 / 商户订单号"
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
        <span class="legend">当前范围的到账监控记录</span>
        <span class="spacer"></span>
        <span class="muted" style="font-size:11px">共 {{ total }} 条</span>
      </div>
      <div class="data-table-wrap">
        <table class="data-table" v-loading="loading" style="min-width:1040px">
          <thead>
            <tr>
              <th>收到时间</th>
              <th>应用</th>
              <th>上报金额与方式</th>
              <th>处理结果</th>
              <th>关联订单</th>
              <th>后续通知</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id">
              <td>
                <b style="font-size:12px">{{ fullDt(row.created_at) }}</b>
              </td>
              <td>
                <b>{{ row.app_name }}</b>
              </td>
              <td>
                <b>{{ channelTypeLabel(row.channel_type) }} ¥{{ amountText(row.price_text) }}</b>
                <span class="cell-sub">到账监控上报</span>
              </td>
              <td>
                <span class="tag" :class="outcomeMeta[row.outcome]?.tone || 'neutral'">
                  {{ outcomeMeta[row.outcome]?.label || row.outcome }}
                </span>
                <span v-if="row.outcome !== 'accepted' && outcomeHint(row.outcome)" class="cell-sub">{{ outcomeHint(row.outcome) }}</span>
              </td>
              <td>
                <b class="mono" style="font-size:11px">{{ row.payment_public_id || '—' }}</b>
                <span class="cell-sub">{{ row.merchant_order_no || '未匹配订单' }}</span>
              </td>
              <td>
                <template v-if="row.notification_job_id">
                  <span class="tag" :class="statusClass(row.notification_status)">
                    {{ notifyStatus[row.notification_status] || row.notification_status }}
                  </span>
                  <span class="cell-sub">已发送 {{ row.notification_attempts }} 次</span>
                </template>
                <span v-else-if="row.success" class="muted">未配置通知地址</span>
                <span v-else class="muted">—</span>
              </td>
              <td style="text-align:right">
                <button class="btn btn-ghost btn-sm" @click="openDetail(row)">查看详情</button>
              </td>
            </tr>
            <tr v-if="!loading && !rows.length">
              <td colspan="7">
                <div class="empty">
                  <strong>暂无到账监控记录</strong>
                  监控端上报后，无论成功还是失败都会出现在这里。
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

    <el-drawer v-model="detailVisible" title="到账监控详情" size="78%" destroy-on-close>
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
              <h3>记录 #{{ detail.id }}</h3>
              <span class="muted">{{ fullDt(detail.created_at) }} · {{ detail.app_name }}</span>
            </div>
            <span class="tag" :class="outcomeMeta[detail.outcome]?.tone || 'neutral'">
              {{ outcomeMeta[detail.outcome]?.label || detail.outcome }}
            </span>
          </div>

          <el-descriptions :column="3" border size="small" class="detail-desc">
            <el-descriptions-item label="应用">{{ detail.app_name }}</el-descriptions-item>
            <el-descriptions-item label="上报渠道">{{ channelTypeLabel(detail.channel_type) }}</el-descriptions-item>
            <el-descriptions-item label="上报金额">¥{{ amountText(detail.price_text) }}</el-descriptions-item>
            <el-descriptions-item label="处理结果">
              <span class="tag" :class="outcomeMeta[detail.outcome]?.tone || 'neutral'">{{ outcomeMeta[detail.outcome]?.label || detail.outcome }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="处理说明" :span="2">{{ detail.message }}</el-descriptions-item>
          </el-descriptions>
          <div v-if="!detail.success && outcomeHint(detail.outcome)" class="callout info" style="margin-bottom:16px"><span>i</span><div>{{ outcomeHint(detail.outcome) }}</div></div>

          <div v-if="detail.payment" class="packet-card">
            <h4>关联支付单</h4>
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="支付单号" :span="3">{{ detail.payment.public_id }} / 平台订单 {{ detail.payment.order_no }} / 商户订单 {{ detail.payment.merchant_order_no }}</el-descriptions-item>
              <el-descriptions-item label="支付状态">
                <span class="tag" :class="statusClass(detail.payment.status)">{{ paymentStatus[detail.payment.status] || detail.payment.status }}</span>
              </el-descriptions-item>
              <el-descriptions-item label="金额">{{ money(detail.payment.amount) }} {{ detail.payment.currency }}</el-descriptions-item>
              <el-descriptions-item label="支付方式">{{ channelTypeLabel(detail.payment.channel_type) }}</el-descriptions-item>
              <el-descriptions-item label="支付时间">{{ fullDt(detail.payment.paid_at) }}</el-descriptions-item>
              <el-descriptions-item label="通知确认">{{ detail.payment.notify_acknowledged ? '已确认' : '尚未确认' }}</el-descriptions-item>
              <el-descriptions-item label="通知地址">{{ detail.payment.notify_url || '未配置' }}</el-descriptions-item>
            </el-descriptions>
          </div>

          <div v-if="detail.notification" class="packet-card">
            <h4>后续通知</h4>
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item label="通知编号">{{ detail.notification.id }}</el-descriptions-item>
              <el-descriptions-item label="事件">{{ eventLabel(detail.notification.event_type) }}</el-descriptions-item>
              <el-descriptions-item label="当前状态">
                <span class="tag" :class="statusClass(detail.notification.status)">{{ notifyStatus[detail.notification.status] || detail.notification.status }}</span>
              </el-descriptions-item>
              <el-descriptions-item label="已发送">{{ detail.notification.attempts }} 次</el-descriptions-item>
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

          <details class="packet-card tech-details">
            <summary>开发者数据包与校验信息</summary>
            <div class="tech-body">
              <div class="packet-block">
                <label>校验与接收信息</label>
                <el-descriptions :column="3" border size="small">
                  <el-descriptions-item label="接入号 mid">{{ detail.mid || '—' }}</el-descriptions-item>
                  <el-descriptions-item label="来源 IP">{{ detail.client_ip || '—' }}</el-descriptions-item>
                  <el-descriptions-item label="处理耗时">{{ detail.duration_ms }} ms</el-descriptions-item>
                  <el-descriptions-item label="接收方式">{{ detail.request.method }} · HTTP 200</el-descriptions-item>
                  <el-descriptions-item label="上报时间戳 t">{{ detail.timestamp_text || '—' }}</el-descriptions-item>
                  <el-descriptions-item label="响应码">{{ detail.response_code }}</el-descriptions-item>
                </el-descriptions>
              </div>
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
              <div class="packet-block"><label>平台响应体</label><pre>{{ prettyJson(detail.response.body) }}</pre></div>
              <p class="muted small">到账监控的上报失败也可能返回 HTTP 200，请以响应体中的 <span class="mono">code</span> 和 <span class="mono">msg</span> 判断是否成功。</p>
            </div>
          </details>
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
.tech-details > summary { cursor:pointer; color:var(--green-800); font-size:13px; font-weight:700; }
.tech-details[open] > summary { margin-bottom:13px; }
.tech-details .packet-meta { margin-top:14px; }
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
