<template>
  <div class="page-container">
    <div class="page-header"><div><h2>全平台支付订单</h2><p>跨商户查询支付单、渠道尝试、通知与退款记录。</p></div></div>
    <div class="search-panel">
      <el-input v-model="filters.q" clearable placeholder="平台订单号 / 商户订单号 / 支付单号" style="width: 245px" @keyup.enter="search" />
      <el-select v-model="filters.status" clearable placeholder="全部状态" style="width: 125px">
        <el-option v-for="(label, key) in paymentStatus" :key="key" :label="label" :value="key" />
      </el-select>
      <el-select v-model="filters.business_type" clearable placeholder="全部类型" style="width: 125px">
        <el-option label="普通支付" value="payment" /><el-option label="充值收款" value="recharge" />
      </el-select>
      <el-select v-model="filters.channel" clearable placeholder="全部渠道" style="width: 125px">
        <el-option label="微信支付" value="wechat_qr" /><el-option label="支付宝" value="alipay_qr" />
      </el-select>
      <el-date-picker v-model="dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" style="width: 240px" />
      <el-button type="primary" @click="search">查询</el-button><el-button @click="reset">重置</el-button>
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
    </div>
    <div class="table-panel">
      <div class="toolbar">
        <span class="muted">共 {{ total }} 笔</span>
        <span class="muted">点击订单行查看渠道尝试、退款和通知明细</span>
      </div>
      <el-table :data="rows" v-loading="loading" @row-click="openDetail" style="cursor: pointer">
        <el-table-column label="支付单信息" min-width="245">
          <template #default="{ row }">
            <b>{{ row.order_no }}</b>
            <div class="sub">支付单号 {{ row.payment_id }}</div>
            <div class="sub">商户订单 {{ row.merchant_order_no }} <el-tag v-if="row.business_type === 'recharge'" type="warning" size="small">充值收款</el-tag></div>
          </template>
        </el-table-column>
        <el-table-column label="商户 / 应用" min-width="205">
          <template #default="{ row }">
            <div class="primary-line">{{ row.merchant_name }}</div>
            <div v-if="row.business_type === 'recharge'" class="sub">充值商户 {{ row.beneficiary_merchant_name || '—' }}</div>
            <div class="sub">{{ row.app_name }}</div>
            <div class="sub">应用 ID {{ row.app_public_id }}</div>
          </template>
        </el-table-column>
        <el-table-column label="商品描述" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">{{ row.description || '—' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="98">
          <template #default="{ row }">
            <el-tag :type="tagType(row.status)">{{ paymentStatus[row.status] || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="渠道" width="95">
          <template #default="{ row }">{{ channelLabel(row.channel) }}<div v-if="row.qrcode_name" class="sub">{{ row.qrcode_name }}</div></template>
        </el-table-column>
        <el-table-column label="金额 / 平台佣金" width="160" align="right">
          <template #default="{ row }">
            <b>{{ money(row.amount) }}</b>
            <div class="sub">
              <template v-if="row.order_amount && row.order_amount !== row.amount">下单 {{ money(row.order_amount) }} · </template>
              佣金 {{ row.commission_amount == null ? '—' : money(row.commission_amount) }}
              <template v-if="row.commission_rate_bps != null"> · {{ feeRate(row.commission_rate_bps) }}</template>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="退款" width="135" align="right">
          <template #default="{ row }">
            <div>已退 {{ money(row.refunded_amount) }}</div>
            <div class="sub">退款中 {{ money(row.refund_pending_amount) }}</div>
            <div class="sub">
              可退 {{ row.status === 'succeeded' ? money(remainingRefund(row)) : '—' }}
            </div>
          </template>
        </el-table-column>
        <el-table-column label="通知确认" width="95">
          <template #default="{ row }">
            <el-tag v-if="row.notify_acknowledged" type="success" size="small">已确认</el-tag>
            <el-tag v-else-if="row.status === 'succeeded'" type="warning" size="small">未确认</el-tag>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="创建 / 过期" width="190">
          <template #default="{ row }">
            <div>{{ dateTime(row.created_at) }}</div>
            <div class="sub">过期 {{ dateTime(row.expires_at) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="支付 / 结束" width="190">
          <template #default="{ row }">
            <div>{{ dateTime(row.paid_at) }}</div>
            <div class="sub">结束 {{ dateTime(row.finalized_at) }}</div>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next" style="margin-top: 14px; justify-content: flex-end" @current-change="load" />
    </div>

    <el-drawer v-model="detail.visible" :title="detail.data ? `支付单 ${detail.data.order_no}` : '支付单详情'" size="62%">
      <div v-loading="detail.loading" v-if="detail.data" class="detail">
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="商户">{{ detail.data.merchant_name }}</el-descriptions-item>
          <el-descriptions-item label="应用">
            {{ detail.data.app_name }}
            <div class="sub">应用 ID {{ detail.data.app_public_id }}</div>
          </el-descriptions-item>
          <el-descriptions-item label="状态"><el-tag :type="tagType(detail.data.status)">{{ paymentStatus[detail.data.status] || detail.data.status }}</el-tag></el-descriptions-item>
          <el-descriptions-item label="支付单号">{{ detail.data.payment_id }}</el-descriptions-item>
          <el-descriptions-item label="商户订单号">{{ detail.data.merchant_order_no }}</el-descriptions-item>
          <el-descriptions-item label="渠道">{{ channelLabel(detail.data.channel) }}</el-descriptions-item>
          <el-descriptions-item label="实付金额">{{ money(detail.data.amount) }}</el-descriptions-item>
          <el-descriptions-item label="下单金额">{{ money(detail.data.order_amount) }}</el-descriptions-item>
          <el-descriptions-item label="收款二维码">
            {{ detail.data.qrcode_name || '—' }}
            <div v-if="detail.data.qrcode_public_id" class="sub">{{ detail.data.qrcode_public_id }}</div>
          </el-descriptions-item>
          <el-descriptions-item label="平台佣金">
            {{ detail.data.commission_amount == null ? '—' : money(detail.data.commission_amount) }}
            <span v-if="detail.data.commission_rate_bps != null" class="muted">（费率 {{ feeRate(detail.data.commission_rate_bps) }}）</span>
            <div v-if="detail.data.commission_refunded_amount" class="sub">已退佣金 {{ money(detail.data.commission_refunded_amount) }}</div>
          </el-descriptions-item>
          <el-descriptions-item label="已退款">{{ money(detail.data.refunded_amount) }}</el-descriptions-item>
          <el-descriptions-item label="退款中">{{ money(detail.data.refund_pending_amount) }}</el-descriptions-item>
          <el-descriptions-item label="可退">
            {{ detail.data.status === 'succeeded' ? money(remainingRefund(detail.data)) : '—' }}
          </el-descriptions-item>
          <el-descriptions-item label="通知确认">
            <el-tag v-if="notifyAckText(detail.data) !== '—'" size="small" :type="notifyAckType(detail.data)">
              {{ notifyAckText(detail.data) }}
            </el-tag>
            <span v-else class="muted">—</span>
          </el-descriptions-item>
          <el-descriptions-item label="商品描述" :span="3">{{ detail.data.description || '—' }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ dateTime(detail.data.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="支付时间">{{ dateTime(detail.data.paid_at) }}</el-descriptions-item>
          <el-descriptions-item label="结束时间">{{ dateTime(detail.data.finalized_at) }}</el-descriptions-item>
          <el-descriptions-item label="过期时间">{{ dateTime(detail.data.expires_at) }}</el-descriptions-item>
          <el-descriptions-item label="最近更新">{{ dateTime(detail.data.updated_at) }}</el-descriptions-item>
        </el-descriptions>

        <div class="detail-actions" v-if="detail.data.can_refund">
          <el-button type="primary" @click="openRefund">平台发起退款</el-button>
          <span class="muted">可退 {{ money(detail.data.amount - detail.data.refunded_amount - detail.data.refund_pending_amount) }}</span>
        </div>

        <h4>渠道尝试</h4>
        <el-table :data="detail.data.attempts" size="small" empty-text="暂无渠道尝试">
          <el-table-column prop="attempt_id" label="尝试编号" min-width="175" />
          <el-table-column label="渠道" width="90"><template #default="{ row }">{{ channelLabel(row.channel) }}</template></el-table-column>
          <el-table-column prop="provider" label="适配器" width="95" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column label="金额" width="90"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
          <el-table-column label="创建时间" width="165"><template #default="{ row }">{{ dateTime(row.created_at) }}</template></el-table-column>
        </el-table>

        <h4>退款记录</h4>
        <el-table :data="detail.data.refunds" size="small" empty-text="暂无退款">
          <el-table-column prop="refund_id" label="退款单" min-width="170" />
          <el-table-column label="金额" width="90"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
          <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag size="small" :type="tagType(row.status)">{{ refundStatus[row.status] || row.status }}</el-tag></template></el-table-column>
          <el-table-column prop="reason" label="原因" min-width="140" show-overflow-tooltip />
          <el-table-column label="创建时间" width="165"><template #default="{ row }">{{ dateTime(row.created_at) }}</template></el-table-column>
        </el-table>

        <h4>通知记录</h4>
        <el-table :data="detail.data.notifications" size="small" empty-text="暂无通知">
          <el-table-column prop="event_type" label="事件" min-width="165" />
          <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag size="small" :type="tagType(row.status)">{{ notifyStatus[row.status] || row.status }}</el-tag></template></el-table-column>
          <el-table-column prop="attempts" label="尝试" width="65" />
          <el-table-column prop="last_error" label="最近错误" min-width="140" show-overflow-tooltip />
          <el-table-column label="最近时间" width="165"><template #default="{ row }">{{ dateTime(row.delivered_at || row.last_attempt_at || row.created_at) }}</template></el-table-column>
        </el-table>
      </div>
    </el-drawer>

    <el-dialog v-model="refund.visible" title="平台发起退款" width="440px">
      <el-alert type="warning" :closable="false" :title="`退款对象：${detail.data?.merchant_name} / ${detail.data?.app_name}。平台发起退款会以平台管理员身份记入业务审计，请确认金额和原因。`" style="margin-bottom: 12px" />
      <el-form label-position="top">
        <el-form-item label="退款金额（元）"><el-input v-model="refund.amount" placeholder="0.00" /></el-form-item>
        <el-form-item label="退款原因"><el-input v-model="refund.reason" type="textarea" :rows="2" maxlength="300" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="refund.visible = false">取消</el-button><el-button type="primary" :loading="refund.saving" @click="submitRefund">确认退款</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import BusinessScopeFilter from '@/components/BusinessScopeFilter.vue'
import { useBusinessScope } from '@/composables/useBusinessScope'
import { channelLabel, dateTime, money, notifyStatus, paymentStatus, refundStatus, tagType } from '@/utils/payment'

const rows = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const filters = reactive({ q: '', status: '', channel: '', business_type: '' })
const dates = ref<[string, string] | null>(null)
const detail = reactive<any>({ visible: false, loading: false, data: null })
const refund = reactive<any>({ visible: false, amount: '', reason: '', saving: false })

function feeRate(bps: number | null | undefined) {
  return bps == null ? '—' : `${(bps / 100).toFixed(2)}%`
}

function remainingRefund(payment: any) {
  return Math.max(
    (payment.amount || 0) - (payment.refunded_amount || 0) - (payment.refund_pending_amount || 0),
    0,
  )
}

function notifyAckText(payment: any) {
  if (payment.notify_acknowledged) return '已确认'
  return payment.status === 'succeeded' ? '未确认' : '—'
}

function notifyAckType(payment: any) {
  return payment.notify_acknowledged ? 'success' : 'warning'
}

async function load() {
  loading.value = true
  try {
    const res = await http.get<any>('/payment-admin/payments', {
      params: {
        page: page.value, page_size: pageSize, q: filters.q || undefined, status: filters.status || undefined,
        channel: filters.channel || undefined, business_type: filters.business_type || undefined, date_from: dates.value?.[0], date_to: dates.value?.[1],
        ...scope.scopeParams.value,
      },
    })
    rows.value = res.items
    total.value = res.total
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function reset() { Object.assign(filters, { q: '', status: '', channel: '', business_type: '' }); dates.value = null; search() }
async function openDetail(row: any) {
  detail.visible = true
  detail.loading = true
  try {
    const res = await http.get<any>(`/payment-admin/payments/${row.id}`)
    detail.data = res.payment
  } catch (e) { ElMessage.error((e as Error).message) } finally { detail.loading = false }
}
function openRefund() {
  const remaining = detail.data.amount - detail.data.refunded_amount - detail.data.refund_pending_amount
  Object.assign(refund, { visible: true, amount: (remaining / 100).toFixed(2), reason: '', saving: false })
}
async function submitRefund() {
  const amount = Math.round(Number(refund.amount) * 100)
  if (!Number.isFinite(amount) || amount <= 0) { ElMessage.warning('请输入正确的退款金额'); return }
  refund.saving = true
  try {
    await http.post(`/payment-admin/payments/${detail.data.id}/refund`, { amount, reason: refund.reason })
    ElMessage.success('退款申请已提交')
    refund.visible = false
    await load()
    await openDetail(detail.data)
  } catch (e) { ElMessage.error((e as Error).message) } finally { refund.saving = false }
}
const scope = useBusinessScope(load)
</script>

<style scoped>
.sub { font-size: 11px; color: #939c96; margin-top: 3px; }
.primary-line { font-weight: 500; }
.detail h4 { margin: 24px 0 10px; color: #334b3e; }
.detail-actions { margin-top: 16px; display: flex; align-items: center; gap: 12px; }
</style>
