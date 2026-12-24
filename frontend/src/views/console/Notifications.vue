<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../../api/http'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { useAuthStore } from '../../stores/auth'
import { dt, notifyStatus, statusClass } from '../../utils/format'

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
    await ElMessageBox.confirm(`将向 ${item.app_name || '该应用'} 重新发送事件 ${item.event_type}，是否继续？`, '确认重发通知', { type: 'warning' })
  } catch { return }
  try { await http.post(`/console/notifications/${item.id}/resend`); ElMessage.success('已重新排入通知队列'); await load() } catch (e) { ElMessage.error((e as Error).message) }
}
function canResend() { return auth.can('merchant:notifications:resend') }
const scope = useScopedLoader(load)
</script>

<template>
  <div>
    <div class="page-head"><div><span class="eyebrow">Webhook delivery</span><h1>通知记录</h1><p>当前范围：{{ scope.scopeLabel }}。支付成功后的商户通知由网关后台发送；一次失败不会影响收款，重试使用相同事件号。</p></div></div>
    <div class="callout info" style="margin-bottom:16px"><span>i</span><div>通知需要网关后台任务进程运行。没有登记回调地址的订单不会生成通知任务，并直接视为无需确认。</div></div>
    <section class="panel">
      <div class="toolbar"><span class="legend">至少一次投递</span><span class="spacer"></span><span class="muted" style="font-size:11px">共 {{ total }} 条</span></div>
      <div class="data-table-wrap"><table class="data-table" v-loading="loading">
        <thead><tr><th>事件</th><th>应用</th><th>支付单 / 商户订单</th><th>方式</th><th>状态</th><th>尝试</th><th>最近结果</th><th>下次 / 送达</th><th></th></tr></thead>
        <tbody>
          <tr v-for="n in items" :key="n.id"><td><b style="font-size:12px">{{ n.event_type }}</b><span class="cell-sub mono">{{ n.event_id }}</span></td><td><b>{{ n.app_name }}</b></td><td><b class="mono" style="font-size:11px">{{ n.payment_public_id || '—' }}</b><span class="cell-sub">{{ n.merchant_order_no }}</span></td><td><span class="tag neutral plain">{{ n.mode === 'legacy' ? '旧版 GET' : 'V1 Webhook' }}</span></td><td><span class="tag" :class="statusClass(n.status)">{{ notifyStatus[n.status] || n.status }}</span></td><td>{{ n.attempts }}</td><td class="muted" style="max-width:200px">{{ n.last_error || (n.last_http_status ? `HTTP ${n.last_http_status}` : '—') }}</td><td class="muted">{{ n.delivered_at ? dt(n.delivered_at) : dt(n.next_attempt_at) }}</td><td style="text-align:right"><button v-if="canResend() && ['failed','delivered'].includes(n.status)" class="btn btn-ghost btn-sm" @click="resend(n)">{{ n.status === 'delivered' ? '重新发送' : '重试' }}</button></td></tr>
          <tr v-if="!loading && !items.length"><td colspan="9"><div class="empty"><strong>暂无通知记录</strong>当前范围“{{ scope.scopeLabel }}”内没有通知任务。</div></td></tr>
        </tbody>
      </table></div>
      <div v-if="total > pageSize" class="pager"><el-pagination background layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="(p: number) => { page = p; load() }" /></div>
    </section>
  </div>
</template>
<style scoped>.pager{display:flex;justify-content:center;padding:18px;border-top:1px solid var(--line)}</style>
