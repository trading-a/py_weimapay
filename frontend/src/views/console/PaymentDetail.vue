<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { cents, channelName, dt, eventLabel, fullDt, money, notifyStatus, paymentStatus, refundStatus, statusClass } from '../../utils/format'

const route = useRoute()
const router = useRouter()
const payment = ref<any>(null)
const loading = ref(true)
const refundDialog = ref(false)
const refunding = ref(false)
const form = reactive({ amount: '', reason: '' })

const remaining = computed(() => payment.value ? payment.value.amount - payment.value.refunded_amount - payment.value.refund_pending_amount : 0)

async function load() {
  loading.value = true
  try {
    const res = await http.get(`/console/payments/${route.params.id}`) as any
    payment.value = res.payment
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}

function openRefund() {
  form.amount = (remaining.value / 100).toFixed(2)
  form.reason = ''
  refundDialog.value = true
}

async function submitRefund() {
  const amount = cents(form.amount)
  if (amount <= 0 || amount > remaining.value) { ElMessage.warning('退款金额必须在可退金额范围内'); return }
  refunding.value = true
  try {
    await http.post(`/console/payments/${payment.value.id}/refunds`, { amount, reason: form.reason })
    ElMessage.success('退款申请已提交，请在退款记录中查看结果')
    refundDialog.value = false
    await load()
  } catch (e) { ElMessage.error((e as Error).message) } finally { refunding.value = false }
}
onMounted(load)
</script>

<template>
  <div v-loading="loading">
    <template v-if="payment">
      <div class="crumbs" style="margin-bottom:17px"><router-link to="/console/payments">支付订单</router-link><span>/</span><span>{{ payment.order_no }}</span></div>
      <div class="page-head">
        <div><span class="eyebrow">Payment detail</span><h1>支付单 <span class="mono">{{ payment.order_no }}</span></h1><p>{{ payment.description || '无订单说明' }} · {{ payment.merchant_name }} / {{ payment.app_name }}</p></div>
        <div class="actions"><button v-if="payment.can_refund && remaining > 0" class="btn btn-primary btn-sm" @click="openRefund">发起退款</button></div>
      </div>
      <div class="hero-strip panel">
        <div><span class="eyebrow">Order amount</span><strong class="hero-amount">{{ money(payment.amount) }}</strong><span class="muted">应付金额</span></div>
        <div class="flow-summary">
          <div><span>当前状态</span><b><span class="tag" :class="statusClass(payment.status)">{{ paymentStatus[payment.status] || payment.status }}</span></b></div>
          <div><span>支付渠道</span><b>{{ channelName(payment.channel) }}</b></div>
          <div><span>商户订单号</span><b class="mono" style="font-size:12px">{{ payment.merchant_order_no }}</b></div>
          <div><span>创建时间</span><b>{{ fullDt(payment.created_at) }}</b></div>
          <div v-if="payment.paid_at"><span>支付时间</span><b>{{ fullDt(payment.paid_at) }}</b></div>
          <div><span>费用</span><b>{{ payment.fee_amount == null ? '支付成功后确认' : money(payment.fee_amount) }}</b></div>
        </div>
      </div>

      <div class="detail-grid">
        <section class="panel">
          <div class="panel-head"><div><h3>状态轨迹</h3><p>渠道处理和最终结果</p></div><span class="tag neutral plain">{{ payment.attempts.length }} 次渠道处理</span></div>
          <div class="panel-body timeline">
            <div class="timeline-item"><i></i><div><b>支付单已创建</b><small>{{ fullDt(payment.created_at) }}</small><p>有效期至 {{ fullDt(payment.expires_at) }}</p></div></div>
            <div v-for="a in payment.attempts" :key="a.attempt_id" class="timeline-item" :class="{ done: a.status === 'succeeded' }"><i></i><div><b>渠道处理 · {{ channelName(a.channel) }} <span class="tag plain" :class="statusClass(a.status)">{{ paymentStatus[a.status] || a.status }}</span></b><small>{{ fullDt(a.created_at) }}</small><p>金额 {{ money(a.amount) }}<span v-if="a.provider === 'test'"> · 测试渠道</span>{{ a.completed_at ? ' · 完成于 ' + dt(a.completed_at) : '' }}</p></div></div>
            <div v-if="payment.paid_at" class="timeline-item done"><i></i><div><b>已确认收到付款</b><small>{{ fullDt(payment.paid_at) }}</small><p>系统已确认到账，订单金额 {{ money(payment.amount) }}。</p></div></div>
            <div v-if="['canceled','expired','failed'].includes(payment.status)" class="timeline-item"><i></i><div><b>支付结束 · {{ paymentStatus[payment.status] }}</b><small>{{ fullDt(payment.finalized_at) }}</small><p>没有确认到账的付款不会计入成功收款。</p></div></div>
          </div>
        </section>

        <div class="side-col">
          <section class="panel">
            <div class="panel-head"><div><h3>金额与通知</h3></div></div>
            <div class="panel-body money-list">
              <div><span>订单金额</span><b>{{ money(payment.amount) }}</b></div>
              <div><span>已成功退款</span><b>{{ money(payment.refunded_amount) }}</b></div>
              <div><span>处理中退款</span><b>{{ money(payment.refund_pending_amount) }}</b></div>
              <div><span>可退余额</span><b class="green">{{ money(remaining) }}</b></div>
              <div class="sep"></div>
              <div><span>通知确认</span><b>{{ payment.notify_acknowledged ? '已确认' : (payment.paid_at ? '等待确认' : '尚未到账') }}</b></div>
              <div><span>平台费用</span><b>{{ payment.fee_amount == null ? '—' : money(payment.fee_amount) }}</b></div>
            </div>
          </section>
          <section class="panel">
            <div class="panel-head"><div><h3>标识信息</h3></div></div>
            <div class="panel-body id-list">
              <div><span>平台支付单号</span><code>{{ payment.payment_id }}</code></div>
              <div><span>平台订单号</span><code>{{ payment.order_no }}</code></div>
              <div><span>应用</span><span>{{ payment.app_name }}（{{ payment.app_id }}）</span></div>
              <div><span>渠道</span><span>{{ channelName(payment.channel) }}</span></div>
            </div>
          </section>
        </div>
      </div>

      <section class="panel" style="margin-top:16px">
        <div class="panel-head"><div><h3>退款记录</h3><p>仅已收款的订单可以退款</p></div></div>
        <div class="data-table-wrap"><table class="data-table">
          <thead><tr><th>退款单号</th><th>退款原因</th><th>金额</th><th>状态</th><th>创建时间</th><th>完成时间</th></tr></thead>
          <tbody>
            <tr v-for="r in payment.refunds" :key="r.refund_id"><td><b class="mono" style="font-size:12px">{{ r.refund_id }}</b><span v-if="r.merchant_refund_no" class="cell-sub">{{ r.merchant_refund_no }}</span></td><td>{{ r.reason || '—' }}</td><td class="num strong">{{ money(r.amount) }}</td><td><span class="tag" :class="statusClass(r.status)">{{ refundStatus[r.status] || r.status }}</span><span v-if="r.failure_reason" class="cell-sub">{{ r.failure_reason }}</span></td><td class="muted">{{ dt(r.created_at) }}</td><td class="muted">{{ dt(r.completed_at) }}</td></tr>
            <tr v-if="!payment.refunds.length"><td colspan="6"><div class="empty"><strong>暂无退款</strong>这笔订单还没有发起过退款。</div></td></tr>
          </tbody>
        </table></div>
      </section>

      <section class="panel" style="margin-top:16px">
        <div class="panel-head"><div><h3>商户通知</h3><p>通知失败不会改变已收款状态</p></div></div>
        <div class="data-table-wrap"><table class="data-table">
          <thead><tr><th>事件</th><th>投递状态</th><th>发送次数</th><th>最近结果</th><th>送达时间</th></tr></thead>
          <tbody>
            <tr v-for="n in payment.notifications" :key="n.id"><td><b style="font-size:12px">{{ eventLabel(n.event_type) }}</b><span class="cell-sub mono">{{ n.event_id }}</span></td><td><span class="tag" :class="statusClass(n.status)">{{ notifyStatus[n.status] || n.status }}</span></td><td>{{ n.attempts }}</td><td class="muted" :title="n.last_error || (n.last_http_status ? `HTTP ${n.last_http_status}` : '')">{{ n.last_http_status ? (n.last_http_status >= 200 && n.last_http_status < 300 ? '已收到响应' : `HTTP ${n.last_http_status}`) : (n.last_error ? '发送异常' : '—') }}</td><td class="muted">{{ dt(n.delivered_at) }}</td></tr>
            <tr v-if="!payment.notifications.length"><td colspan="5"><div class="empty"><strong>还没有通知记录</strong>这笔订单没有登记通知地址，或尚未成功收款。</div></td></tr>
          </tbody>
        </table></div>
      </section>

      <el-dialog v-model="refundDialog" title="发起退款" width="440px">
        <div class="callout info" style="margin-bottom:16px"><span>i</span><div>退款对象：<strong>{{ payment.merchant_name }} / {{ payment.app_name }}</strong>。当前可退 <strong>{{ money(remaining) }}</strong>；提交后由系统向支付渠道发起退款，处理中的退款不能再重复使用额度。</div></div>
        <div class="field" style="margin-bottom:14px"><label>退款金额（元）</label><input v-model="form.amount" class="field-input" inputmode="decimal" placeholder="0.00" /><div class="hint">以人民币元填写，最多两位小数，提交后会换算为整数分。</div></div>
        <div class="field"><label>退款原因</label><textarea v-model="form.reason" class="field-input" maxlength="300" placeholder="例如：用户申请取消服务（可选）"></textarea></div>
        <template #footer><button class="btn btn-ghost" @click="refundDialog=false">取消</button><button class="btn btn-primary" :disabled="refunding" @click="submitRefund" style="margin-left:8px">{{ refunding ? '提交中…' : '确认退款' }}</button></template>
      </el-dialog>
    </template>
  </div>
</template>

<style scoped>
.page-head h1 .mono { font-family:Consolas,monospace; font-size:24px; font-weight:500; letter-spacing:-.04em; }
.hero-strip { display:flex; justify-content:space-between; align-items:center; gap:30px; padding:23px 25px; margin-bottom:16px; }
.hero-amount { display:block; font-family:Georgia,serif; font-size:36px; font-weight:500; letter-spacing:-.03em; margin:11px 0 3px; }
.flow-summary { display:grid; grid-template-columns:repeat(3,auto); gap:16px 34px; }
.flow-summary > div > span { display:block; color:var(--muted); font-size:10px; margin-bottom:6px; }
.flow-summary b { font-size:12px; font-weight:600; } .flow-summary .tag { font-size:11px; }
.detail-grid { display:grid; grid-template-columns:minmax(0,1.3fr) minmax(280px,.7fr); gap:16px; }
.side-col { display:flex; flex-direction:column; gap:16px; }
.timeline { display:flex; flex-direction:column; gap:0; }
.timeline-item { display:flex; gap:13px; position:relative; padding-bottom:24px; }
.timeline-item:last-child { padding-bottom:0; }
.timeline-item > i { width:9px; height:9px; border-radius:50%; border:2px solid #b4bfb5; background:var(--card); margin-top:4px; flex:0 0 auto; z-index:1; }
.timeline-item.done > i { background:var(--green-600); border-color:var(--green-600); box-shadow:0 0 0 4px #e8f0e9; }
.timeline-item:not(:last-child)::after { content:""; position:absolute; left:4px; top:16px; bottom:0; width:1px; background:#e4e5dc; }
.timeline-item b { font-size:12px; font-weight:650; } .timeline-item small { display:block; color:#8b958d; font-size:10px; margin:4px 0; } .timeline-item p { margin:0; color:var(--muted); font-size:12px; line-height:1.65; }
.timeline-item b .tag { margin-left:6px; font-size:10px; }
.money-list > div { display:flex; justify-content:space-between; align-items:center; font-size:12px; padding:8px 0; color:var(--muted); }
.money-list b { color:var(--ink); font-weight:650; font-variant-numeric:tabular-nums; } .money-list b.green { color:var(--green-700); }
.money-list .sep { height:1px; background:var(--line); margin:6px 0; }
.id-list > div { display:flex; flex-direction:column; gap:4px; padding-bottom:11px; margin-bottom:11px; border-bottom:1px solid #efeee6; }
.id-list > div:last-child { border-bottom:0; margin-bottom:0; padding-bottom:0; }
.id-list span:first-child { color:var(--muted); font-size:10px; } .id-list span:last-child,.id-list code { font-size:11px; word-break:break-all; }
.id-list code { background:#f2f0e7; padding:5px 7px; border-radius:5px; color:#486252; }
@media(max-width:1050px){.detail-grid{grid-template-columns:1fr}.hero-strip{align-items:flex-start;flex-direction:column}.flow-summary{grid-template-columns:1fr 1fr}}
</style>
