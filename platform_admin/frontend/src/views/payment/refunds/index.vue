<template>
  <div class="page-container">
    <div class="page-header"><div><h2>全平台退款记录</h2><p>查看各商户退款金额、原因和最终结果。</p></div></div>
    <div class="search-panel">
      <el-select v-model="status" clearable placeholder="全部状态" style="width: 130px">
        <el-option label="退款中" value="processing" /><el-option label="已退款" value="succeeded" /><el-option label="退款失败" value="failed" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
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
      <div class="toolbar"><span class="muted">共 {{ total }} 笔</span></div>
      <el-table :data="rows" v-loading="loading">
        <el-table-column label="退款单" min-width="210"><template #default="{ row }"><b>{{ row.refund_id }}</b><div class="sub">{{ row.merchant_refund_no || '平台或控制台发起' }}</div></template></el-table-column>
        <el-table-column label="支付单 / 商户" min-width="220"><template #default="{ row }">{{ row.order_no }}<div class="sub">{{ row.merchant_order_no }} · {{ row.merchant_name }}</div></template></el-table-column>
        <el-table-column label="应用" min-width="130"><template #default="{ row }">{{ row.app_name }}</template></el-table-column>
        <el-table-column label="金额" width="95" align="right"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
        <el-table-column label="原因" min-width="190" show-overflow-tooltip><template #default="{ row }">{{ row.reason || '—' }}</template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="tagType(row.status)">{{ refundStatus[row.status] || row.status }}</el-tag></template></el-table-column>
        <el-table-column label="创建 / 完成" width="185"><template #default="{ row }">{{ dateTime(row.created_at) }}<div class="sub">完成 {{ dateTime(row.completed_at) }}</div></template></el-table-column>
      </el-table>
      <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next" style="margin-top: 14px; justify-content: flex-end" @current-change="load" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import { dateTime, money, refundStatus, tagType } from '@/utils/payment'
import BusinessScopeFilter from '@/components/BusinessScopeFilter.vue'
import { useBusinessScope } from '@/composables/useBusinessScope'
const rows = ref<any[]>([]); const total = ref(0); const loading = ref(false); const page = ref(1); const pageSize = 20; const status = ref('')
async function load() {
  loading.value = true
  try { const res = await http.get<any>('/payment-admin/refunds', { params: { page: page.value, page_size: pageSize, status: status.value || undefined, ...scope.scopeParams.value } }); rows.value = res.items; total.value = res.total } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function search() { page.value = 1; load() }
const scope = useBusinessScope(load)
</script>
<style scoped>.sub{font-size:11px;color:#939c96;margin-top:3px}</style>
