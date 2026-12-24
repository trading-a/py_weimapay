<script setup lang="ts">
import type { AppOption, MerchantOption } from '@/composables/useBusinessScope'

defineProps<{
  merchants: MerchantOption[]
  apps: AppOption[]
  merchantId?: number
  appPublicId?: string
  hasScope: boolean
}>()

const emit = defineEmits<{
  (event: 'merchant-change', value: number | undefined): void
  (event: 'app-change', value: string | undefined): void
  (event: 'clear'): void
}>()

function onMerchant(value: number | '' | undefined) {
  emit('merchant-change', value === '' || value == null ? undefined : Number(value))
}
function onApp(value: string | undefined) {
  emit('app-change', value || undefined)
}
</script>

<template>
  <div class="business-scope">
    <span class="scope-caption">筛选范围</span>
    <el-select
      :model-value="merchantId ?? ''"
      clearable
      filterable
      placeholder="全部商户"
      class="scope-merchant"
      @change="onMerchant"
    >
      <el-option
        v-for="merchant in merchants"
        :key="merchant.id"
        :label="merchant.name"
        :value="merchant.id"
      />
    </el-select>
    <el-select
      :model-value="appPublicId ?? ''"
      clearable
      filterable
      :disabled="!merchantId"
      :placeholder="merchantId ? '该商户全部应用' : '先选择商户'"
      class="scope-app"
      @change="onApp"
    >
      <el-option
        v-for="app in apps"
        :key="app.public_id"
        :label="app.status === 'disabled' ? `${app.name}（已停用）` : app.name"
        :value="app.public_id"
      />
    </el-select>
    <el-tag v-if="merchantId && appPublicId" size="small" type="success" effect="plain">
      {{ apps.find((app) => app.public_id === appPublicId)?.name || appPublicId }}
    </el-tag>
    <el-button v-if="hasScope" link type="primary" @click="emit('clear')">查看全平台</el-button>
    <span v-if="hasScope" class="scope-warning">仅影响本页经营数据</span>
  </div>
</template>

<style scoped>
.business-scope { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.scope-caption { color: #6f7b73; font-size: 12px; font-weight: 600; }
.scope-merchant { width: 190px; }
.scope-app { width: 190px; }
.scope-warning { color: #9a7a51; font-size: 12px; }
</style>
