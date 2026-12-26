<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import { cents, channelName, dt, eventLabel, fullDt, money, notifyStatus, paymentStatus, refundStatus, statusTagType } from '../../utils/format'

const route = useRoute()
const router = useRouter()
const payment = ref<any>(null)
const loading = ref(true)
const loadFailed = ref(false)
const refundDialog = ref(false)
const refunding = ref(false)
const form = reactive({ amount: '', reason: '' })
const supplementDialog = ref(false)
const supplementing = ref(false)
const supplementForm = reactive({ reason: '', evidence_no: '' })
const resendingId = ref<number | null>(null)
const supplementOutcome: Record<string, string> = {
  succeeded: '补单成功',
  notification_failed: '通知失败',
  state_conflict: '状态冲突',
  already_succeeded: '已由其他路径成功',
}

function supplementTagType(outcome: string): 'success' | 'warning' | 'danger' | 'info' {
  if (outcome === 'succeeded') return 'success'
  if (outcome === 'already_succeeded') return 'info'
  return 'danger'
}

const remaining = computed(() => payment.value ? payment.value.amount - payment.value.refunded_amount - payment.value.refund_pending_amount : 0)

async function load() {
  loading.value = true
  loadFailed.value = false
  try {
    const res = await http.get(`/console/payments/${route.params.id}`) as any
    payment.value = res.payment
  } catch (e) {
    if (!payment.value) loadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    loading.value = false
  }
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
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    refunding.value = false
  }
}

async function resendNotification(item: any) {
  try {
    await ElMessageBox.confirm(
      `将向 ${payment.value?.app_name || '订单通知地址'} 重新发送“${eventLabel(item.event_type)}”通知，是否继续？`,
      '确认重发通知',
      { type: 'warning', customClass: 'console-message-box' },
    )
  } catch { return }
  resendingId.value = item.id
  try {
    const res = await http.post(`/console/notifications/${item.id}/resend`) as any
    ElMessage.success(res?.status === 'pending' ? '已重新排入通知队列' : '通知正在处理中，无需重复操作')
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    resendingId.value = null
  }
}

function openSupplement() {
  supplementForm.reason = ''
  supplementForm.evidence_no = ''
  supplementDialog.value = true
}

async function submitSupplement() {
  if (!supplementForm.reason.trim()) {
    ElMessage.warning('请填写补单原因')
    return
  }
  supplementing.value = true
  try {
    await http.post(
      `/console/payments/${payment.value.id}/supplement`,
      {
        reason: supplementForm.reason.trim(),
        evidence_no: supplementForm.evidence_no.trim(),
      },
      { timeout: 20000 },
    )
    ElMessage.success('补单成功，订单已确认收款')
    supplementDialog.value = false
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    supplementing.value = false
  }
}

onMounted(() => { void load() })
</script>

<template>
  <div class="console-page payment-detail">
    <div v-if="payment" v-loading="loading" element-loading-text="正在刷新支付单详情…" class="payment-detail__content">
      <ConsolePageHeader>
        <template #title>支付单 <span class="console-mono payment-detail__number">{{ payment.order_no }}</span></template>
        <template #description>{{ payment.description || '无订单说明' }} · {{ payment.merchant_name }} / {{ payment.app_name }} <el-tag v-if="payment.business_type === 'recharge'" type="warning" size="small">充值收款</el-tag><span v-if="payment.business_type === 'recharge'"> · 充值商户：{{ payment.beneficiary_merchant_name || '—' }}</span></template>
        <template #actions>
          <el-button @click="router.push('/console/payments')">返回支付订单</el-button>
          <el-button v-if="payment.can_supplement" type="warning" @click="openSupplement">补单</el-button>
          <el-button v-if="payment.can_refund && remaining > 0" type="primary" @click="openRefund">发起退款</el-button>
        </template>
      </ConsolePageHeader>

      <section class="console-card payment-hero">
        <div class="payment-hero__amount">
          <span>实付金额</span>
          <strong>{{ money(payment.amount) }}</strong>
          <small class="console-muted">下单金额 {{ money(payment.order_amount) }}</small>
        </div>
        <div class="payment-hero__summary">
          <div><span>当前状态</span><b><el-tag :type="statusTagType(payment.status)" size="small">{{ paymentStatus[payment.status] || payment.status }}</el-tag></b></div>
          <div><span>支付渠道</span><b>{{ channelName(payment.channel) }}</b></div>
          <div><span>商户订单号</span><b class="console-mono">{{ payment.merchant_order_no }}</b></div>
          <div><span>创建时间</span><b>{{ fullDt(payment.created_at) }}</b></div>
          <div v-if="payment.paid_at"><span>支付时间</span><b>{{ fullDt(payment.paid_at) }}</b></div>
          <div><span>平台佣金</span><b>{{ payment.commission_amount == null ? '支付成功后确认' : money(payment.commission_amount) }}<template v-if="payment.commission_rate_bps != null">（{{ (payment.commission_rate_bps / 100).toFixed(2) }}%）</template></b></div>
        </div>
      </section>

      <div class="payment-detail__grid">
        <section class="console-card">
          <div class="console-card__head">
            <div><h3>状态轨迹</h3><p>渠道处理和最终结果</p></div>
            <el-tag type="info" size="small" effect="plain">{{ payment.attempts.length }} 次渠道处理</el-tag>
          </div>
          <div class="payment-timeline">
            <div class="payment-timeline__item"><i></i><div><b>支付单已创建</b><small>{{ fullDt(payment.created_at) }}</small><p>有效期至 {{ fullDt(payment.expires_at) }}</p></div></div>
            <div v-for="a in payment.attempts" :key="a.attempt_id" class="payment-timeline__item" :class="{ done: a.status === 'succeeded' }"><i></i><div><b>渠道处理 · {{ channelName(a.channel) }} <el-tag :type="statusTagType(a.status)" size="small" effect="plain">{{ paymentStatus[a.status] || a.status }}</el-tag></b><small>{{ fullDt(a.created_at) }}</small><p>金额 {{ money(a.amount) }}<span v-if="a.provider === 'test'"> · 测试渠道</span>{{ a.completed_at ? ' · 完成于 ' + dt(a.completed_at) : '' }}</p></div></div>
            <div v-if="payment.paid_at" class="payment-timeline__item done"><i></i><div><b>已确认收到付款</b><small>{{ fullDt(payment.paid_at) }}</small><p>系统已确认到账，订单金额 {{ money(payment.amount) }}。</p></div></div>
            <div v-if="['canceled', 'expired', 'failed'].includes(payment.status)" class="payment-timeline__item"><i></i><div><b>支付结束 · {{ paymentStatus[payment.status] }}</b><small>{{ fullDt(payment.finalized_at) }}</small><p>没有确认到账的付款不会计入成功收款。</p></div></div>
          </div>
        </section>

        <div class="payment-detail__side">
          <section class="console-card">
            <div class="console-card__head"><div><h3>金额与通知</h3></div></div>
            <div class="console-detail-list">
              <div><span>下单金额</span><b>{{ money(payment.order_amount) }}</b></div>
              <div><span>实付金额</span><b>{{ money(payment.amount) }}</b></div>
              <div><span>已成功退款</span><b>{{ money(payment.refunded_amount) }}</b></div>
              <div><span>处理中退款</span><b>{{ money(payment.refund_pending_amount) }}</b></div>
              <div><span>可退余额</span><b style="color: var(--console-primary)">{{ money(remaining) }}</b></div>
              <div><span>通知确认</span><b>{{ payment.notify_acknowledged ? '已确认' : (payment.paid_at ? '等待确认' : '尚未到账') }}</b></div>
              <div><span>平台佣金</span><b>{{ payment.commission_amount == null ? '—' : money(payment.commission_amount) }}<template v-if="payment.commission_rate_bps != null">（费率 {{ (payment.commission_rate_bps / 100).toFixed(2) }}%）</template></b></div>
              <div><span>已退佣金</span><b>{{ money(payment.commission_refunded_amount) }}</b></div>
            </div>
          </section>
          <section class="console-card">
            <div class="console-card__head"><div><h3>标识信息</h3></div></div>
            <div class="payment-identifiers">
              <div><span>平台支付单号</span><code class="console-mono">{{ payment.payment_id }}</code></div>
              <div><span>平台订单号</span><code class="console-mono">{{ payment.order_no }}</code></div>
              <div><span>应用</span><span>{{ payment.app_name }}（{{ payment.app_id }}）</span></div>
              <div><span>渠道</span><span>{{ channelName(payment.channel) }}</span></div>
              <div><span>收款二维码</span><span>{{ payment.qrcode_name || '—' }}<template v-if="payment.qrcode_public_id"> · <code class="console-mono">{{ payment.qrcode_public_id }}</code></template></span></div>
            </div>
          </section>
        </div>
      </div>

      <section class="console-card">
        <div class="console-card__head"><div><h3>退款记录</h3><p>仅已收款的订单可以退款</p></div></div>
        <el-table :data="payment.refunds" row-key="refund_id">
          <el-table-column label="退款单号" min-width="200">
            <template #default="{ row }">
              <span class="console-mono" style="font-weight: 600">{{ row.refund_id }}</span>
              <span v-if="row.merchant_refund_no" class="console-cell-sub">{{ row.merchant_refund_no }}</span>
            </template>
          </el-table-column>
          <el-table-column label="退款原因" min-width="160" show-overflow-tooltip>
            <template #default="{ row }">{{ row.reason || '—' }}</template>
          </el-table-column>
          <el-table-column label="金额" width="120" align="right" header-align="right" class-name="console-numeric-column">
            <template #default="{ row }"><b class="console-number">{{ money(row.amount) }}</b></template>
          </el-table-column>
          <el-table-column label="状态" min-width="115">
            <template #default="{ row }">
              <el-tag :type="statusTagType(row.status)" size="small">{{ refundStatus[row.status] || row.status }}</el-tag>
              <span v-if="row.failure_reason" class="console-cell-sub">{{ row.failure_reason }}</span>
            </template>
          </el-table-column>
          <el-table-column label="创建时间" width="165">
            <template #default="{ row }"><span class="console-muted">{{ dt(row.created_at) }}</span></template>
          </el-table-column>
          <el-table-column label="完成时间" width="165">
            <template #default="{ row }"><span class="console-muted">{{ dt(row.completed_at) }}</span></template>
          </el-table-column>
          <template #empty>
            <div class="console-empty console-empty--small"><strong>暂无退款</strong><span>这笔订单还没有发起过退款。</span></div>
          </template>
        </el-table>
      </section>

      <section v-if="payment.business_type !== 'recharge'" class="console-card">
        <div class="console-card__head"><div><h3>商户通知</h3><p>通知失败不会改变已收款状态</p></div></div>
        <el-alert
          v-if="payment.status === 'succeeded' && !payment.notify_acknowledged"
          class="console-alert"
          type="warning"
          :closable="false"
          show-icon
          title="订单已确认收款，但商户通知尚未确认"
          description="请等待系统自动重试，或在下方“商户通知”中对失败/已送达的通知重新发送；已收款订单无需补单。"
          style="margin-bottom: 12px"
        />
        <el-table :data="payment.notifications" row-key="id">
          <el-table-column label="事件" min-width="175">
            <template #default="{ row }">
              <span style="font-weight: 600">{{ eventLabel(row.event_type) }}</span>
              <span class="console-cell-sub console-mono">{{ row.event_id }}</span>
            </template>
          </el-table-column>
          <el-table-column label="投递状态" width="112">
            <template #default="{ row }"><el-tag :type="statusTagType(row.status)" size="small">{{ notifyStatus[row.status] || row.status }}</el-tag></template>
          </el-table-column>
          <el-table-column label="发送次数" width="92" align="right" header-align="right" class-name="console-numeric-column">
            <template #default="{ row }">{{ row.attempts }}</template>
          </el-table-column>
          <el-table-column label="最近结果" min-width="145" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="console-muted" :title="row.last_error || (row.last_http_status ? `响应状态 ${row.last_http_status}` : '')">
                {{ row.last_http_status ? (row.last_http_status >= 200 && row.last_http_status < 300 ? '已收到响应' : `响应状态 ${row.last_http_status}`) : (row.last_error ? '发送异常' : '—') }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="送达 / 下次尝试" width="175">
            <template #default="{ row }">
              <span class="console-muted">{{ row.delivered_at ? dt(row.delivered_at) : (row.next_attempt_at ? '下次 ' + dt(row.next_attempt_at) : '—') }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="110" align="center">
            <template #default="{ row }">
              <el-button
                v-if="['failed', 'delivered'].includes(row.status)"
                link
                type="primary"
                :loading="resendingId === row.id"
                @click="resendNotification(row)"
              >{{ row.status === 'delivered' ? '重新发送' : '重试' }}</el-button>
              <span v-else class="console-muted">{{ row.status === 'retrying' ? '等待重试' : '等待投递' }}</span>
            </template>
          </el-table-column>
          <template #empty>
            <div class="console-empty console-empty--small"><strong>还没有通知记录</strong><span>这笔订单没有登记通知地址，或尚未成功收款。</span></div>
          </template>
        </el-table>
      </section>

      <section class="console-card">
        <div class="console-card__head"><div><h3>补单记录</h3><p>补单原因、凭证号与同步通知结果</p></div></div>
        <el-table :data="payment.manual_completions || []" row-key="id">
          <el-table-column label="时间" width="165">
            <template #default="{ row }"><span class="console-muted">{{ fullDt(row.created_at) }}</span></template>
          </el-table-column>
          <el-table-column label="操作人" min-width="150">
            <template #default="{ row }">
              <span>{{ row.operator_display_name || row.operator_email || '—' }}</span>
              <span v-if="row.operator_email && row.operator_display_name" class="console-cell-sub">{{ row.operator_email }}</span>
            </template>
          </el-table-column>
          <el-table-column label="原因" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">{{ row.reason || '—' }}</template>
          </el-table-column>
          <el-table-column label="凭证号" min-width="140" show-overflow-tooltip>
            <template #default="{ row }"><span class="console-mono">{{ row.evidence_no || '—' }}</span></template>
          </el-table-column>
          <el-table-column label="结果" width="125">
            <template #default="{ row }">
              <el-tag :type="supplementTagType(row.outcome)" size="small">{{ supplementOutcome[row.outcome] || row.outcome }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="HTTP" width="75">
            <template #default="{ row }"><span class="console-muted">{{ row.http_status ?? '—' }}</span></template>
          </el-table-column>
          <el-table-column label="说明" min-width="160" show-overflow-tooltip>
            <template #default="{ row }"><span class="console-muted">{{ row.error_message || '—' }}</span></template>
          </el-table-column>
          <template #empty>
            <div class="console-empty console-empty--small"><strong>暂无补单记录</strong><span>这笔订单还没有执行过补单。</span></div>
          </template>
        </el-table>
      </section>

      <el-dialog v-model="supplementDialog" title="补单" width="500px" class="console-dialog" :close-on-click-modal="false">
        <el-alert
          v-if="payment.business_type === 'recharge'"
          class="console-alert"
          type="warning"
          :closable="false"
          show-icon
          title="补单会直接确认充值收款并入账"
          description="确认后订单置为已支付，并给充值目标商户的账户入账；请先核实实际到账。重复补单不会重复入账。"
          style="margin-bottom: 14px"
        />
        <el-alert
          v-else
          class="console-alert"
          type="warning"
          :closable="false"
          show-icon
          title="补单会立即向订单通知地址发送支付成功通知"
          description="只有商户服务器返回 HTTP 2xx 且正文去空白后为 success，才会把订单置为已成功；通知失败不会改变订单状态。请确认已核实实际到账。"
          style="margin-bottom: 14px"
        />
        <div class="console-detail-list" style="margin-bottom: 12px">
          <div><span>平台订单号</span><b class="console-mono">{{ payment.order_no }}</b></div>
          <div><span>商户订单号</span><b class="console-mono">{{ payment.merchant_order_no }}</b></div>
          <div><span>实付金额</span><b>{{ money(payment.amount) }}</b></div>
          <div><span>当前状态</span><b>{{ paymentStatus[payment.status] || payment.status }}</b></div>
        </div>
        <div class="console-form-grid" style="grid-template-columns: minmax(0, 1fr)">
          <div class="console-form-item">
            <label>补单原因（必填）</label>
            <el-input
              v-model="supplementForm.reason"
              type="textarea"
              :rows="3"
              maxlength="300"
              show-word-limit
              placeholder="例如：用户已付款但监控端未上报，已核对到账记录"
            />
          </div>
          <div class="console-form-item">
            <label>凭证号 / 流水号（可选）</label>
            <el-input v-model="supplementForm.evidence_no" maxlength="120" placeholder="例如：微信/支付宝交易流水号" />
          </div>
        </div>
        <template #footer>
          <el-button @click="supplementDialog = false">取消</el-button>
          <el-button type="warning" :loading="supplementing" @click="submitSupplement">{{ supplementing ? '补单中…' : '确认补单' }}</el-button>
        </template>
      </el-dialog>

      <el-dialog v-model="refundDialog" title="发起退款" width="460px" class="console-dialog" :close-on-click-modal="false">
        <el-alert
          class="console-alert"
          type="info"
          :closable="false"
          show-icon
          :title="`退款对象：${payment.merchant_name} / ${payment.app_name}。当前可退 ${money(remaining)}。`"
          description="提交后由系统向支付渠道发起退款，处理中的退款不能再重复使用额度。"
          style="margin-bottom: 14px"
        />
        <div class="console-form-grid" style="grid-template-columns: minmax(0, 1fr)">
          <div class="console-form-item">
            <label>退款金额（元）</label>
            <el-input v-model="form.amount" inputmode="decimal" placeholder="0.00" />
            <div class="console-hint">以人民币元填写，最多两位小数，提交后会换算为整数分。</div>
          </div>
          <div class="console-form-item">
            <label>退款原因</label>
            <el-input v-model="form.reason" type="textarea" :rows="3" maxlength="300" placeholder="例如：用户申请取消服务（可选）" />
          </div>
        </div>
        <template #footer>
          <el-button @click="refundDialog = false">取消</el-button>
          <el-button type="primary" :loading="refunding" @click="submitRefund">{{ refunding ? '提交中…' : '确认退款' }}</el-button>
        </template>
      </el-dialog>
    </div>

    <div v-else v-loading="loading" element-loading-text="正在加载支付单详情…" class="console-card payment-detail__loading">
      <div v-if="loadFailed && !loading" class="console-empty">
        <strong>支付单详情加载失败</strong>
        <span>请检查网络或稍后重试。</span>
        <div>
          <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
          <el-button size="small" @click="router.push('/console/payments')">返回支付订单</el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.payment-detail__number { font-size: 17px; font-weight: 600; }
.payment-detail__content { display: flex; min-width: 0; flex-direction: column; gap: 16px; }
.payment-detail__loading { min-height: 360px; }
.payment-hero { display: flex; align-items: center; justify-content: space-between; gap: 28px; padding: 20px; }
.payment-hero__amount { flex: 0 0 auto; }
.payment-hero__amount > span, .payment-hero__amount > small { display: block; color: var(--console-text-3); font-size: 12px; }
.payment-hero__amount strong { display: block; margin: 6px 0 3px; font-size: 32px; font-weight: 700; line-height: 1.25; font-variant-numeric: tabular-nums; }
.payment-hero__summary { display: grid; grid-template-columns: repeat(3, minmax(120px, auto)); gap: 14px 32px; }
.payment-hero__summary > div > span { display: block; margin-bottom: 5px; color: var(--console-text-3); font-size: 11px; }
.payment-hero__summary b { font-size: 12px; font-weight: 600; word-break: break-all; }
.payment-detail__grid { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(280px, 0.7fr); gap: 16px; align-items: start; }
.payment-detail__side { display: flex; flex-direction: column; gap: 16px; }
.payment-timeline__item { position: relative; display: flex; gap: 12px; padding-bottom: 22px; }
.payment-timeline__item:last-child { padding-bottom: 0; }
.payment-timeline__item > i { z-index: 1; width: 9px; height: 9px; flex: 0 0 auto; margin-top: 4px; background: var(--console-panel); border: 2px solid #94a3b8; border-radius: 50%; }
.payment-timeline__item.done > i { background: var(--console-primary); border-color: var(--console-primary); box-shadow: 0 0 0 4px var(--console-primary-soft); }
.payment-timeline__item:not(:last-child)::after { position: absolute; top: 16px; bottom: 0; left: 4px; width: 1px; background: var(--console-border); content: ""; }
.payment-timeline__item b { font-size: 12px; font-weight: 600; }
.payment-timeline__item small { display: block; margin: 4px 0; color: var(--console-text-3); font-size: 11px; }
.payment-timeline__item p { margin: 0; color: var(--console-text-3); font-size: 12px; line-height: 1.65; }
.payment-timeline__item b .el-tag { margin-left: 5px; }
.payment-identifiers > div { display: flex; flex-direction: column; gap: 4px; padding-bottom: 10px; margin-bottom: 10px; border-bottom: 1px solid var(--console-border); }
.payment-identifiers > div:last-child { padding-bottom: 0; margin-bottom: 0; border-bottom: 0; }
.payment-identifiers span:first-child { color: var(--console-text-3); font-size: 11px; }
.payment-identifiers code { padding: 5px 7px; color: var(--console-text-1); font-size: 11px; word-break: break-all; background: var(--console-panel-2); border-radius: 4px; }
@media (max-width: 1050px) {
  .payment-detail__grid { grid-template-columns: 1fr; }
  .payment-hero { align-items: flex-start; flex-direction: column; gap: 16px; }
  .payment-hero__summary { grid-template-columns: repeat(2, minmax(0, 1fr)); width: 100%; }
}
@media (max-width: 600px) {
  .payment-hero__summary { grid-template-columns: 1fr; }
}
</style>
