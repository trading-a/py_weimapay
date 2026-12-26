<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import { dateTime, merchantStatus, money, tagType } from '@/utils/payment'

const rows = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const filters = reactive({ q: '', status: '' })
const drawer = reactive<any>({ visible: false, merchant: null, items: [], total: 0, page: 1, pageSize: 20, loading: false })
const creditDialog = reactive<any>({ visible: false, mode: 'recharge', merchant: null, amount: 100, reason: '', evidence_no: '', request_id: '', saving: false })

const billTypes = [
  { value: '', label: '全部类型' },
  { value: 'recharge', label: '在线充值' },
  { value: 'admin_recharge', label: '管理员充值' },
  { value: 'admin_gift', label: '管理员赠送' },
  { value: 'system_gift', label: '系统赠送' },
  { value: 'commission', label: '佣金扣费' },
  { value: 'commission_refund', label: '佣金退回' },
]

async function load() {
  loading.value = true
  try {
    const res = await http.get<any>('/payment-admin/wallets', {
      params: { page: page.value, page_size: pageSize, q: filters.q || undefined, status: filters.status || undefined },
    })
    rows.value = res.items || []
    total.value = res.total || 0
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}

function search() { page.value = 1; load() }
function reset() { filters.q = ''; filters.status = ''; search() }

async function loadLedger() {
  if (!drawer.merchant) return
  drawer.loading = true
  try {
    const res = await http.get<any>(`/payment-admin/wallets/${drawer.merchant.id}/ledger`, {
      params: { page: drawer.page, page_size: drawer.pageSize },
    })
    drawer.items = res.items || []
    drawer.total = res.total || 0
  } catch (e) { ElMessage.error((e as Error).message) } finally { drawer.loading = false }
}

async function openLedger(row: any) {
  Object.assign(drawer, { visible: true, merchant: row, items: [], total: 0, page: 1 })
  await loadLedger()
}

function requestNo() {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

function openCredit(row: any, mode: 'recharge' | 'gift') {
  Object.assign(creditDialog, {
    visible: true,
    mode,
    merchant: row,
    amount: 100,
    reason: '',
    evidence_no: '',
    request_id: requestNo(),
    saving: false,
  })
}

async function submitCredit() {
  if (!creditDialog.amount || creditDialog.amount <= 0) {
    ElMessage.warning('请输入大于零的金额')
    return
  }
  if (creditDialog.mode === 'gift' && !creditDialog.reason.trim()) {
    ElMessage.warning('请填写赠送原因')
    return
  }
  creditDialog.saving = true
  try {
    const path = creditDialog.mode === 'recharge' ? 'manual-recharge' : 'manual-gift'
    const result = await http.post<any>(`/payment-admin/wallets/${creditDialog.merchant.id}/${path}`, {
      amount: Math.round(Number(creditDialog.amount) * 100),
      reason: creditDialog.reason.trim(),
      evidence_no: creditDialog.evidence_no.trim(),
      request_id: creditDialog.request_id,
    })
    ElMessage.success(creditDialog.mode === 'recharge' ? '手工充值成功' : '手工赠送成功')
    creditDialog.visible = false
    await load()
    if (drawer.visible && drawer.merchant?.id === creditDialog.merchant.id) {
      drawer.merchant.balance = result?.balance ?? drawer.merchant.balance
      await loadLedger()
    }
  } catch (e) { ElMessage.error((e as Error).message) } finally { creditDialog.saving = false }
}

onMounted(load)
</script>

<template>
  <div class="page-container">
    <div class="page-header">
      <div><h2>商户账户</h2><p>查看商户预付款余额和变动记录；管理员可以手工充值或手工赠送，只增加余额。</p></div>
    </div>
    <div class="search-panel">
      <el-input v-model="filters.q" clearable placeholder="商户名称 / 编号 / 联系邮箱" style="width: 240px" @keyup.enter="search" />
      <el-select v-model="filters.status" clearable placeholder="全部状态" style="width: 130px">
        <el-option label="待审核" value="pending" />
        <el-option label="已启用" value="active" />
        <el-option label="已暂停" value="suspended" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="reset">重置</el-button>
    </div>
    <div class="table-panel">
      <div class="toolbar"><span class="muted">共 {{ total }} 家商户</span></div>
      <el-table :data="rows" v-loading="loading">
        <el-table-column label="商户" min-width="220">
          <template #default="{ row }"><b>{{ row.name }}</b><div class="sub">{{ row.public_id }}</div></template>
        </el-table-column>
        <el-table-column label="归属账号" min-width="180">
          <template #default="{ row }">{{ row.owner_display_name || '—' }}<div class="sub">{{ row.owner_email || '—' }}</div></template>
        </el-table-column>
        <el-table-column label="状态" width="95"><template #default="{ row }"><el-tag :type="tagType(row.status)">{{ merchantStatus[row.status] || row.status }}</el-tag></template></el-table-column>
        <el-table-column label="平台佣金费率" width="120"><template #default="{ row }">{{ ((row.commission_rate_bps || 0) / 100).toFixed(2) }}%</template></el-table-column>
        <el-table-column label="账户余额" width="130" align="right"><template #default="{ row }"><b :class="{ negative: row.balance < 0 }">{{ money(row.balance) }}</b></template></el-table-column>
        <el-table-column label="操作" width="250" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openLedger(row)">变动记录</el-button>
            <el-button type="primary" link @click="openCredit(row, 'recharge')">手工充值</el-button>
            <el-button type="warning" link @click="openCredit(row, 'gift')">手工赠送</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next" style="margin-top: 14px; justify-content: flex-end" @current-change="load" />
    </div>

    <el-drawer v-model="drawer.visible" :title="`${drawer.merchant?.name || ''} 账户变动`" size="720px">
      <div class="drawer-head">
        <span>当前余额</span><b>{{ money(drawer.merchant?.balance) }}</b>
      </div>
      <el-table :data="drawer.items" v-loading="drawer.loading" size="small" empty-text="暂无变动记录">
        <el-table-column label="时间" width="150"><template #default="{ row }">{{ dateTime(row.created_at) }}</template></el-table-column>
        <el-table-column label="类型" width="100"><template #default="{ row }"><el-tag size="small" type="info">{{ row.bill_label }}</el-tag></template></el-table-column>
        <el-table-column label="金额" width="100" align="right"><template #default="{ row }"><span :class="row.amount >= 0 ? 'amount-plus' : 'amount-minus'">{{ row.amount >= 0 ? '+' : '-' }}{{ money(Math.abs(row.amount)) }}</span></template></el-table-column>
        <el-table-column label="余额" width="100" align="right"><template #default="{ row }">{{ money(row.balance_after) }}</template></el-table-column>
        <el-table-column label="操作人" width="100"><template #default="{ row }">{{ row.operator_name || '—' }}</template></el-table-column>
        <el-table-column label="说明" min-width="160"><template #default="{ row }">{{ row.reason || '—' }}<div v-if="row.reference_no || row.evidence_no" class="sub">{{ row.reference_no || row.evidence_no }}</div></template></el-table-column>
      </el-table>
      <el-pagination v-model:current-page="drawer.page" :page-size="drawer.pageSize" :total="drawer.total" layout="prev, pager, next" style="margin-top: 14px; justify-content: flex-end" @current-change="loadLedger" />
    </el-drawer>

    <el-dialog v-model="creditDialog.visible" :title="creditDialog.mode === 'recharge' ? '管理员手工充值' : '管理员手工赠送'" width="440px">
      <el-form label-position="top">
        <el-form-item label="商户">{{ creditDialog.merchant?.name }}</el-form-item>
        <el-form-item label="金额（元）" required>
          <el-input-number v-model="creditDialog.amount" :min="0.01" :max="1000000" :precision="2" :step="100" style="width: 100%" />
        </el-form-item>
        <el-form-item v-if="creditDialog.mode === 'recharge'" label="外部凭证号">
          <el-input v-model="creditDialog.evidence_no" maxlength="120" placeholder="例如：线下转账流水号" />
        </el-form-item>
        <el-form-item :label="creditDialog.mode === 'gift' ? '赠送原因' : '原因'" :required="creditDialog.mode === 'gift'">
          <el-input v-model="creditDialog.reason" type="textarea" :rows="3" maxlength="300" placeholder="请填写说明" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="creditDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="creditDialog.saving" @click="submitCredit">确认{{ creditDialog.mode === 'recharge' ? '充值' : '赠送' }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.drawer-head { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
.drawer-head b { font-size: 24px; }
.negative, .amount-minus { color: #dc2626; }
.amount-plus { color: #16a34a; }
.sub { font-size: 11px; color: #939c96; margin-top: 3px; }
</style>
