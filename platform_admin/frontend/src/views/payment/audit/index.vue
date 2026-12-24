<template>
  <div class="page-container">
    <div class="page-header"><div><h2>业务审计</h2><p>记录平台管理员和商户对业务数据的关键操作；平台用户与商户用户按 actor_type 区分。</p></div></div>
    <div class="search-panel">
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
      <div class="toolbar"><span class="muted">共 {{ total }} 条 · 最近优先</span></div>
      <el-table :data="rows" v-loading="loading">
        <el-table-column label="时间" width="175"><template #default="{ row }">{{ dateTime(row.created_at) }}</template></el-table-column>
        <el-table-column label="操作者" width="135"><template #default="{ row }"><el-tag size="small" :type="row.actor_type === 'platform_admin' ? 'success' : 'info'">{{ row.actor_type === 'platform_admin' ? '平台管理员' : (row.actor_type === 'system' ? '系统' : '商户用户') }}</el-tag><div class="sub">#{{ row.actor_user_id ?? '—' }}</div></template></el-table-column>
        <el-table-column prop="action" label="动作" width="175" />
        <el-table-column label="对象" min-width="250"><template #default="{ row }"><span v-if="row.merchant_name">{{ row.merchant_name }} · </span><span v-if="row.app_name">{{ row.app_name }} · </span>{{ row.target_type }} {{ row.target_id }}</template></el-table-column>
        <el-table-column prop="detail" label="说明" min-width="200" show-overflow-tooltip />
        <el-table-column prop="ip_address" label="来源 IP" width="130" />
      </el-table>
      <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="prev, pager, next" style="margin-top: 14px; justify-content: flex-end" @current-change="load" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import { dateTime } from '@/utils/payment'
import BusinessScopeFilter from '@/components/BusinessScopeFilter.vue'
import { useBusinessScope } from '@/composables/useBusinessScope'
const rows = ref<any[]>([]); const total = ref(0); const loading = ref(false); const page = ref(1); const pageSize = 100
async function load() {
  loading.value = true
  try { const res = await http.get<any>('/payment-admin/audit', { params: { page: page.value, page_size: pageSize, ...scope.scopeParams.value } }); rows.value = res.items; total.value = res.total } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
const scope = useBusinessScope(load)
</script>
<style scoped>.sub{font-size:11px;color:#939c96;margin-top:3px}</style>
