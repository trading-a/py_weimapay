<template>
  <div class="page-container">
    <div class="page-header">
      <div><h2>商户审核</h2><p>平台管理员只管理商户状态，不进入商户工作空间；通过后可按商户查看经营数据。</p></div>
    </div>
    <el-alert type="info" :closable="false" show-icon title="审核通过后商户可启用收款；暂停仅阻止新建支付，已有订单仍可确认和退款。" style="margin-bottom: 14px" />
    <div class="search-panel">
      <el-input v-model="filters.q" clearable placeholder="商户名称 / 编号 / 联系人" style="width: 240px" @keyup.enter="search" />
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
        <el-table-column label="联系人" min-width="190">
          <template #default="{ row }">{{ row.contact_name || '—' }}<div class="sub">{{ row.contact_email }} · {{ row.contact_phone || '未填电话' }}</div></template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }"><el-tag :type="tagType(row.status)">{{ merchantStatus[row.status] || row.status }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="apps_count" label="应用数" width="80" align="center" />
        <el-table-column label="平台佣金费率" width="120">
          <template #default="{ row }">{{ ((row.commission_rate_bps || 0) / 100).toFixed(2) }}%</template>
        </el-table-column>
        <el-table-column label="申请 / 审核" width="180"><template #default="{ row }">{{ dateTime(row.created_at) }}<div class="sub">审核 {{ dateTime(row.approved_at) }}</div></template></el-table-column>
        <el-table-column label="说明" min-width="150" show-overflow-tooltip><template #default="{ row }">{{ row.review_reason || row.remark || '—' }}</template></el-table-column>
        <el-table-column label="经营数据" width="100" fixed="right">
          <template #default="{ row }"><router-link :to="{ path: '/payment/statistics', query: { merchant_id: String(row.id) } }" style="color: #287052">查看</router-link></template>
        </el-table-column>
        <el-table-column label="操作" width="170" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.status !== 'active'" type="primary" link @click="openReview(row, 'approve')">{{ row.status === 'pending' ? '审核通过' : '重新启用' }}</el-button>
            <el-button v-else type="danger" link @click="openReview(row, 'suspend')">暂停</el-button>
            <el-button type="primary" link @click="openRate(row)">费率</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next" style="margin-top: 14px; justify-content: flex-end" @current-change="load" />
    </div>

    <el-dialog v-model="rateDialog.visible" title="修改平台佣金费率" width="420px">
      <el-form label-position="top">
        <el-form-item label="商户">{{ rateDialog.target?.name }}</el-form-item>
        <el-form-item label="佣金费率（%）">
          <el-input-number v-model="rateDialog.percent" :min="0" :max="50" :precision="2" :step="0.1" style="width: 100%" />
          <div class="sub">只影响之后创建的订单，已有订单按创建时快照计算。</div>
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="rateDialog.visible = false">取消</el-button><el-button type="primary" :loading="rateDialog.saving" @click="submitRate">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="dialog.visible" :title="dialog.mode === 'approve' ? '通过商户审核' : '暂停商户'" width="460px">
      <el-alert v-if="dialog.mode === 'approve'" type="info" :closable="false" title="启用后，该商户名下已发布的应用可以创建支付单。若商户尚无任何应用，将自动创建普通应用“默认收款应用”。" />
      <el-alert v-else type="warning" :closable="false" title="暂停后商户不能新建收款，进行中的支付单仍按渠道结果确认。" />
      <el-form label-position="top" style="margin-top: 15px">
        <el-form-item :label="dialog.mode === 'approve' ? '审核备注' : '暂停原因 *'">
          <el-input v-model="dialog.reason" type="textarea" :rows="3" maxlength="500" placeholder="请填写原因" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog.visible = false">取消</el-button>
        <el-button :type="dialog.mode === 'approve' ? 'primary' : 'danger'" :loading="dialog.saving" @click="submitReview">确认{{ dialog.mode === 'approve' ? '启用' : '暂停' }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import { dateTime, merchantStatus, tagType } from '@/utils/payment'

const rows = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const filters = reactive({ q: '', status: '' })
const dialog = reactive<any>({ visible: false, mode: 'approve', target: null, reason: '', saving: false })
const rateDialog = reactive<any>({ visible: false, target: null, percent: 0, saving: false })

async function load() {
  loading.value = true
  try {
    const res = await http.get<any>('/payment-admin/merchants', {
      params: { page: page.value, page_size: pageSize, q: filters.q || undefined, status: filters.status || undefined },
    })
    rows.value = res.items
    total.value = res.total
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function reset() { filters.q = ''; filters.status = ''; search() }
function openReview(row: any, mode: string) {
  Object.assign(dialog, { visible: true, mode, target: row, reason: mode === 'approve' ? '审核通过' : '', saving: false })
}
async function submitReview() {
  if (dialog.mode === 'suspend' && !dialog.reason.trim()) { ElMessage.warning('请填写暂停原因'); return }
  dialog.saving = true
  try {
    const action = dialog.mode === 'approve' ? 'approve' : 'suspend'
    const result = await http.post<any>(`/payment-admin/merchants/${dialog.target.id}/${action}`, { reason: dialog.reason })
    ElMessage.success(dialog.mode === 'approve'
      ? (result?.default_app_created ? '商户已启用，并已创建默认收款应用' : '商户已启用')
      : '商户已暂停')
    dialog.visible = false
    await load()
  } catch (e) { ElMessage.error((e as Error).message) } finally { dialog.saving = false }
}
function openRate(row: any) {
  Object.assign(rateDialog, { visible: true, target: row, percent: Number(((row.commission_rate_bps || 0) / 100).toFixed(2)), saving: false })
}
async function submitRate() {
  rateDialog.saving = true
  try {
    await http.patch(`/payment-admin/merchants/${rateDialog.target.id}/commission-rate`, {
      commission_rate_bps: Math.round(Number(rateDialog.percent) * 100),
    })
    ElMessage.success('平台佣金费率已更新')
    rateDialog.visible = false
    await load()
  } catch (e) { ElMessage.error((e as Error).message) } finally { rateDialog.saving = false }
}
onMounted(load)
</script>

<style scoped>
.sub { font-size: 11px; color: #939c96; margin-top: 3px; }
</style>
