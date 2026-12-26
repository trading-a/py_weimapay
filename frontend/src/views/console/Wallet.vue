<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import ConsolePagination from '../../components/ConsolePagination.vue'
import { dt, fullDt, money, paymentStatus, statusTagType } from '../../utils/format'

const wallet = ref<any>({
  balance: 0,
  merchant_name: '',
  commission_rate_bps: 0,
  recharge: { available: false, unavailable_reason: '', preset_amounts: [], custom_amount_enabled: false, channels: [] },
})
const loading = ref(true)
const selectedPreset = ref<number | null>(null)
const customAmount = ref<number | null>(null)
const channelType = ref<number | null>(null)
const creating = ref(false)
const recharges = ref<any[]>([])
const rechargeTotal = ref(0)
const rechargePage = ref(1)
const rechargePageSize = ref(10)
const ledger = ref<any[]>([])
const ledgerTotal = ref(0)
const ledgerPage = ref(1)
const ledgerPageSize = ref(20)
const billType = ref('')
let pollTimer: number | undefined

const billTypes = [
  { value: '', label: '全部类型' },
  { value: 'recharge', label: '在线充值' },
  { value: 'admin_recharge', label: '管理员充值' },
  { value: 'admin_gift', label: '管理员赠送' },
  { value: 'system_gift', label: '系统赠送' },
  { value: 'commission', label: '佣金扣费' },
  { value: 'commission_refund', label: '佣金退回' },
]
const inArrears = computed(() => Number(wallet.value.balance || 0) < 0)
const rechargeConfig = computed(() => wallet.value.recharge || {})
const channels = computed(() => rechargeConfig.value.channels || [])
const presets = computed(() => rechargeConfig.value.preset_amounts || [])
const canRecharge = computed(() => Boolean(rechargeConfig.value.available) && channels.value.length > 0)
const chosenAmount = computed(() => {
  if (selectedPreset.value) return selectedPreset.value
  if (rechargeConfig.value.custom_amount_enabled && customAmount.value) return Math.round(customAmount.value * 100)
  return 0
})

async function loadWallet() {
  loading.value = true
  try {
    wallet.value = await http.get('/console/wallet') as any
    if (channelType.value === null && channels.value.length) channelType.value = channels.value[0].channel_type
    if (selectedPreset.value === null && presets.value.length) selectedPreset.value = presets.value[0]
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    loading.value = false
  }
}

async function loadRecharges() {
  try {
    const res = await http.get('/console/wallet/recharges', {
      params: { page: rechargePage.value, page_size: rechargePageSize.value },
    }) as any
    recharges.value = res.items || []
    rechargeTotal.value = res.total || 0
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

async function loadLedger() {
  try {
    const res = await http.get('/console/wallet/ledger', {
      params: { page: ledgerPage.value, page_size: ledgerPageSize.value, bill_type: billType.value || undefined },
    }) as any
    ledger.value = res.items || []
    ledgerTotal.value = res.total || 0
  } catch (e) {
    ElMessage.error((e as Error).message)
  }
}

function choosePreset(amount: number) {
  selectedPreset.value = amount
  customAmount.value = null
}

function onCustomInput() {
  selectedPreset.value = null
}

function requestNo() {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

async function submitRecharge() {
  if (!canRecharge.value) {
    ElMessage.warning(rechargeConfig.value.unavailable_reason || '充值功能暂不可用')
    return
  }
  if (!chosenAmount.value) {
    ElMessage.warning('请选择或输入充值金额')
    return
  }
  creating.value = true
  try {
    const res = await http.post('/console/wallet/recharges', {
      amount: chosenAmount.value,
      channel_type: channelType.value,
      request_no: requestNo(),
    }) as any
    await loadRecharges()
    if (res.pay_url) window.open(res.pay_url, '_blank', 'noopener')
    ElMessage.success('充值单已创建，请在收银台完成支付')
    startPolling()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    creating.value = false
  }
}

function startPolling() {
  if (pollTimer) window.clearInterval(pollTimer)
  let remaining = 40
  pollTimer = window.setInterval(async () => {
    remaining -= 1
    await Promise.all([loadRecharges(), loadWallet(), loadLedger()])
    const pending = recharges.value.some((item) =>
      ['pending', 'requires_action', 'processing'].includes(item.status),
    )
    if (remaining <= 0 || !pending) {
      if (pollTimer) window.clearInterval(pollTimer)
      pollTimer = undefined
    }
  }, 3000)
}

function searchLedger() {
  ledgerPage.value = 1
  void loadLedger()
}

function refreshAll() {
  void Promise.all([loadWallet(), loadRecharges(), loadLedger()])
}

onMounted(async () => {
  await Promise.all([loadWallet(), loadRecharges(), loadLedger()])
})
onUnmounted(() => {
  if (pollTimer) window.clearInterval(pollTimer)
})
</script>

<template>
  <div class="console-page">
    <ConsolePageHeader
      title="账户充值"
      description="充值款进入当前商户的预付款账户；每个商户单独记账，切换商户后查看各自账户。"
    />

    <el-alert
      v-if="inArrears"
      type="error"
      :closable="false"
      show-icon
      title="预付款余额为负，新建支付订单将被拒绝"
      description="请先充值；已有的待支付订单仍会确认成功并继续扣减佣金。"
      style="margin-bottom: 14px"
    />

    <section class="console-card wallet-summary" v-loading="loading">
      <div>
        <span class="wallet-label">{{ wallet.merchant_name || '当前商户' }}账户余额</span>
        <strong class="wallet-balance" :class="{ negative: inArrears }">{{ money(wallet.balance) }}</strong>
        <span class="wallet-hint">当前平台佣金费率：{{ ((wallet.commission_rate_bps || 0) / 100).toFixed(2) }}%；在线充值、管理员充值和赠送都会记入账户变动记录</span>
      </div>
      <div class="wallet-actions">
        <el-button @click="refreshAll">刷新</el-button>
      </div>
    </section>

    <section class="console-card">
      <div class="wallet-section-head"><h3>在线充值</h3></div>
      <el-alert
        v-if="!canRecharge"
        type="warning"
        :closable="false"
        show-icon
        :title="rechargeConfig.unavailable_reason || '充值功能暂不可用'"
        description="在线充值不可用时，可联系平台管理员进行手工充值或赠送。"
      />
      <template v-else>
        <div class="wallet-presets">
          <el-button
            v-for="amount in presets"
            :key="amount"
            :type="selectedPreset === amount ? 'primary' : 'default'"
            @click="choosePreset(amount)"
          >
            {{ money(amount) }}
          </el-button>
        </div>
        <div v-if="rechargeConfig.custom_amount_enabled" class="wallet-custom">
          <span>自定义金额（元）</span>
          <el-input-number
            v-model="customAmount"
            :min="rechargeConfig.min_amount / 100"
            :max="rechargeConfig.max_amount / 100"
            :precision="0"
            :step="100"
            @change="onCustomInput"
          />
          <span class="wallet-hint">范围 {{ rechargeConfig.min_amount / 100 }} 到 {{ rechargeConfig.max_amount / 100 }} 元</span>
        </div>
        <div class="wallet-submit">
          <span>支付方式</span>
          <el-select v-model="channelType" style="width: 160px">
            <el-option v-for="item in channels" :key="item.code" :label="item.display_name" :value="item.channel_type" />
          </el-select>
          <span class="wallet-selected">充值金额：{{ money(chosenAmount) }}</span>
          <el-button type="primary" :loading="creating" @click="submitRecharge">创建充值单</el-button>
        </div>
      </template>
    </section>

    <section class="console-card">
      <div class="wallet-section-head"><h3>充值记录</h3></div>
      <el-table :data="recharges" size="small" empty-text="暂无充值记录">
        <el-table-column label="创建时间" width="150"><template #default="{ row }">{{ dt(row.created_at) }}</template></el-table-column>
        <el-table-column label="订单号" min-width="170"><template #default="{ row }">{{ row.order_no }}</template></el-table-column>
        <el-table-column label="申请金额" width="110" align="right"><template #default="{ row }">{{ money(row.order_amount) }}</template></el-table-column>
        <el-table-column label="实付金额" width="110" align="right"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag size="small" :type="statusTagType(row.status)">{{ paymentStatus[row.status] || row.status }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="90"><template #default="{ row }"><a v-if="row.pay_url" :href="row.pay_url" target="_blank" rel="noopener">继续支付</a><span v-else class="muted">—</span></template></el-table-column>
      </el-table>
      <ConsolePagination v-model:page="rechargePage" v-model:page-size="rechargePageSize" :total="rechargeTotal" @change="loadRecharges" />
    </section>

    <section class="console-card">
      <div class="wallet-section-head">
        <h3>账户变动记录</h3>
        <el-select v-model="billType" placeholder="全部类型" style="width: 140px" @change="searchLedger">
          <el-option v-for="item in billTypes" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
      </div>
      <el-table :data="ledger" size="small" empty-text="暂无变动记录">
        <el-table-column label="时间" width="150"><template #default="{ row }">{{ fullDt(row.created_at) }}</template></el-table-column>
        <el-table-column label="类型" width="110"><template #default="{ row }"><el-tag size="small" type="info">{{ row.bill_label }}</el-tag></template></el-table-column>
        <el-table-column label="金额" width="120" align="right"><template #default="{ row }"><span :class="row.amount >= 0 ? 'amount-plus' : 'amount-minus'">{{ row.amount >= 0 ? '+' : '-' }}{{ money(Math.abs(row.amount)) }}</span></template></el-table-column>
        <el-table-column label="余额" width="120" align="right"><template #default="{ row }">{{ money(row.balance_after) }}</template></el-table-column>
        <el-table-column label="关联单号" min-width="150"><template #default="{ row }">{{ row.reference_no || row.evidence_no || '—' }}</template></el-table-column>
        <el-table-column label="操作人" width="100"><template #default="{ row }">{{ row.operator_name || '—' }}</template></el-table-column>
        <el-table-column label="说明" min-width="180"><template #default="{ row }">{{ row.reason || '—' }}</template></el-table-column>
      </el-table>
      <ConsolePagination v-model:page="ledgerPage" v-model:page-size="ledgerPageSize" :total="ledgerTotal" @change="loadLedger" />
    </section>
  </div>
</template>

<style scoped>
.wallet-summary { display: flex; justify-content: space-between; align-items: center; gap: 16px; padding: 20px; margin-bottom: 16px; }
.wallet-label { display: block; color: #6b7280; font-size: 13px; }
.wallet-balance { display: block; font-size: 34px; line-height: 1.3; margin: 4px 0; }
.wallet-balance.negative { color: #dc2626; }
.wallet-hint { color: #6b7280; font-size: 12px; }
.wallet-actions { display: flex; gap: 8px; }
.console-card { margin-bottom: 16px; }
.wallet-section-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.wallet-section-head h3 { margin: 0; }
.wallet-presets { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
.wallet-custom, .wallet-submit { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 10px; }
.wallet-selected { margin-left: auto; font-weight: 600; }
.amount-plus { color: #16a34a; }
.amount-minus { color: #dc2626; }
.muted { color: #9ca3af; }
</style>
