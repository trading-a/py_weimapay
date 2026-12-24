<template>
  <div class="page-container">
    <div class="page-header"><div><h2>应用概览（只读）</h2><p>跨商户查看应用接入方式、渠道和费率；不显示密钥，也不能修改应用。</p></div></div>
    <el-alert type="info" :closable="false" show-icon title="应用的新增、配置和密钥轮换由对应商户在独立商户工作台完成。平台管理员不设置商户成员身份。" style="margin-bottom: 14px" />
    <div class="search-panel">
      <el-input v-model="q" clearable placeholder="应用名称 / 公开 ID / 接入号" style="width: 260px" @keyup.enter="search" />
      <el-select v-model="merchantId" clearable filterable placeholder="全部商户" style="width: 190px" @change="search">
        <el-option v-for="merchant in merchants" :key="merchant.id" :label="merchant.name" :value="merchant.id" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
    </div>
    <div class="table-panel">
      <el-table :data="rows" v-loading="loading" empty-text="还没有接入应用">
        <el-table-column label="应用" min-width="210">
          <template #default="{ row }"><b>{{ row.name }}</b><div class="sub">{{ row.merchant_name }} · {{ row.public_id }}</div></template>
        </el-table-column>
        <el-table-column label="旧版接入号" width="150"><template #default="{ row }">{{ row.legacy_mid || '未设置' }}<div class="sub">{{ row.legacy_key_set ? '通信密钥已配置' : '未配置密钥' }}</div></template></el-table-column>
        <el-table-column label="V1 接口" width="170"><template #default="{ row }">{{ row.v2_key_id || '未设置' }}<div class="sub">{{ row.v2_secret_set ? '密钥已配置' : '未配置密钥' }}</div></template></el-table-column>
        <el-table-column label="可用渠道" min-width="170"><template #default="{ row }">{{ channelsOf(row) }}</template></el-table-column>
        <el-table-column label="费率 / 有效期" width="140"><template #default="{ row }">{{ (row.fee_bps / 100).toFixed(2) }}%<div class="sub">{{ row.legacy_timeout_minutes }} 分钟</div></template></el-table-column>
        <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'">{{ row.status === 'active' ? '已启用' : '已停用' }}</el-tag></template></el-table-column>
        <el-table-column label="更新时间" width="175"><template #default="{ row }">{{ dateTime(row.updated_at) }}</template></el-table-column>
        <el-table-column label="经营数据" width="120" fixed="right"><template #default="{ row }"><router-link :to="{ path: '/payment/payments', query: { merchant_id: String(row.merchant_id), app: row.public_id } }" style="color: #287052">查看该应用</router-link></template></el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import { channelLabel, dateTime } from '@/utils/payment'

const rows = ref<any[]>([])
const q = ref('')
const merchantId = ref<number | undefined>(undefined)
const merchants = ref<any[]>([])
const loading = ref(false)
function channelsOf(row: any) {
  const codes = row.allowed_channels?.length ? row.allowed_channels : row.available_channels.filter((c: any) => c.enabled).map((c: any) => c.code)
  return codes.map((code: string) => channelLabel(code)).join(' / ') || '未配置'
}
async function load() {
  loading.value = true
  try {
    const res = await http.get<any>('/payment-admin/apps', { params: { page_size: 100, q: q.value.trim() || undefined, merchant_id: merchantId.value || undefined } })
    rows.value = res.items
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function search() { load() }
onMounted(async () => {
  try { merchants.value = (await http.get<any>('/payment-admin/merchants', { params: { page_size: 100 } })).items || [] } catch { /* optional */ }
  await load()
})
</script>

<style scoped>
.sub { font-size: 11px; color: #939c96; margin-top: 3px; }
</style>
