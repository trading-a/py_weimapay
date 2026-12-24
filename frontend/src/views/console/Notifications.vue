<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../../api/http'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { useAuthStore } from '../../stores/auth'
import { dt, eventLabel, notifyStatus, statusClass } from '../../utils/format'

const auth = useAuthStore()
const items = ref<any[]>([])
const loading = ref(false)
const total = ref(0)
const page = ref(1)
const pageSize = 20

async function load() {
  loading.value = true
    try { const res = await http.get('/console/notifications', { params: { page: page.value, page_size: pageSize, ...scope.scopeParams } }) as any; items.value = res.items; total.value = res.total } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
async function resend(item: any) {
  try {
    await ElMessageBox.confirm(`将向 ${item.app_name || '该应用'} 重新发送“${eventLabel(item.event_type)}”通知，是否继续？`, '确认重发通知', { type: 'warning' })
  } catch { return }
  try { await http.post(`/console/notifications/${item.id}/resend`); ElMessage.success('已安排重新发送'); await load() } catch (e) { ElMessage.error((e as Error).message) }
}
function canResend() { return auth.can('merchant:notifications:resend') }
const scope = useScopedLoader(load)
</script>

<template>
  <div>
    <div class="page-head"><div><span class="eyebrow">Notification log</span><h1>通知记录</h1><p>当前范围：{{ scope.scopeLabel }}。支付成功后，系统会按订单登记的通知地址发送通知；一次失败不会影响已确认的收款。</p></div></div>
    <div class="callout info" style="margin-bottom:16px"><span>i</span><div>没有登记通知地址的订单不会发送通知。通知连续失败时，请先确认通知地址能正常访问，再在本页重试。</div></div>
    <section class="panel">
      <div class="toolbar"><span class="toolbar-title">通知记录</span><span class="spacer"></span><span class="muted" style="font-size:11px">共 {{ total }} 条</span></div>
      <div class="data-table-wrap"><table class="data-table" v-loading="loading">
          <thead><tr><th>事件</th><th>应用</th><th>支付单 / 商户订单</th><th>状态</th><th>发送次数</th><th>最近结果</th><th>下次 / 送达</th><th></th></tr></thead>
          <tbody>
          <tr v-for="n in items" :key="n.id"><td><b style="font-size:12px">{{ eventLabel(n.event_type) }}</b><span class="cell-sub mono">{{ n.event_id }}</span></td><td><b>{{ n.app_name }}</b></td><td><b class="mono" style="font-size:11px">{{ n.payment_public_id || '—' }}</b><span class="cell-sub">{{ n.merchant_order_no }}</span></td><td><span class="tag" :class="statusClass(n.status)">{{ notifyStatus[n.status] || n.status }}</span></td><td>{{ n.attempts }}</td><td class="muted" style="max-width:200px" :title="n.last_error || (n.last_http_status ? `HTTP ${n.last_http_status}` : '')">{{ n.last_http_status ? (n.last_http_status >= 200 && n.last_http_status < 300 ? '已收到响应' : `HTTP ${n.last_http_status}`) : (n.last_error ? '发送异常' : '—') }}</td><td class="muted">{{ n.delivered_at ? dt(n.delivered_at) : dt(n.next_attempt_at) }}</td><td style="text-align:right"><button v-if="canResend() && ['failed','delivered'].includes(n.status)" class="btn btn-ghost btn-sm" @click="resend(n)">{{ n.status === 'delivered' ? '重新发送' : '重试' }}</button></td></tr>
          <tr v-if="!loading && !items.length"><td colspan="8"><div class="empty"><strong>暂无通知记录</strong>当前范围“{{ scope.scopeLabel }}”内还没有通知记录。</div></td></tr>
        </tbody>
      </table></div>
      <div v-if="total > pageSize" class="pager"><el-pagination background layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p: number) => { page = p; load() }" /></div>
    </section>
  </div>
</template>
<style scoped>.pager{display:flex;justify-content:center;padding:18px;border-top:1px solid var(--line)}</style>
