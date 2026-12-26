<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'

const loading = ref(false)
const saving = ref(false)
const merchants = ref<any[]>([])
const apps = ref<any[]>([])
const status = ref<any>({ available: false, unavailable_reason: '' })
const form = reactive({
  enabled: false,
  collector_merchant_id: null as number | null,
  collector_app_id: null as number | null,
  presets: [50, 100, 500, 1000] as number[],
  custom_amount_enabled: true,
  min_yuan: 1,
  max_yuan: 10000,
})

async function loadMerchants() {
  const res = await http.get<any>('/payment-admin/merchants', { params: { page: 1, page_size: 100, status: 'active' } })
  merchants.value = res.items || []
}

async function loadApps() {
  apps.value = []
  if (!form.collector_merchant_id) return
  const res = await http.get<any>('/payment-admin/apps', { params: { merchant_id: form.collector_merchant_id, page: 1, page_size: 100 } })
  apps.value = (res.items || []).filter((item: any) => item.status === 'active')
}

async function load() {
  loading.value = true
  try {
    const data = await http.get<any>('/payment-admin/recharge-settings')
    status.value = data
    form.enabled = Boolean(data.enabled)
    form.collector_merchant_id = data.collector_merchant_id || null
    form.collector_app_id = data.collector_app_id || null
    form.presets = (data.preset_amounts || [5000, 10000, 50000, 100000]).map((item: number) => item / 100)
    form.custom_amount_enabled = data.custom_amount_enabled !== false
    form.min_yuan = (data.min_amount || 100) / 100
    form.max_yuan = (data.max_amount || 1000000) / 100
    await loadMerchants()
    await loadApps()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    loading.value = false
  }
}

watch(() => form.collector_merchant_id, async () => {
  if (!form.collector_merchant_id) {
    apps.value = []
    form.collector_app_id = null
    return
  }
  await loadApps()
  if (!apps.value.some((item) => item.id === form.collector_app_id)) {
    form.collector_app_id = apps.value[0]?.id || null
  }
})

function addPreset() {
  if (form.presets.length >= 20) return
  form.presets.push(100)
}

function removePreset(index: number) {
  form.presets.splice(index, 1)
}

async function save() {
  if (!form.collector_merchant_id || !form.collector_app_id) {
    ElMessage.warning('请选择收款商户和应用')
    return
  }
  if (!form.presets.length && !form.custom_amount_enabled) {
    ElMessage.warning('关闭自定义金额时至少保留一个预设金额')
    return
  }
  saving.value = true
  try {
    await http.put('/payment-admin/recharge-settings', {
      enabled: form.enabled,
      collector_merchant_id: form.collector_merchant_id,
      collector_app_id: form.collector_app_id,
      preset_amounts: form.presets.map((item) => Math.round(Number(item) * 100)),
      custom_amount_enabled: form.custom_amount_enabled,
      min_amount: Math.round(Number(form.min_yuan) * 100),
      max_amount: Math.round(Number(form.max_yuan) * 100),
    })
    ElMessage.success('充值设置已保存')
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-container">
    <div class="page-header">
      <div><h2>充值设置</h2><p>选择平台在线充值的收款商户和应用，配置商户可选的充值金额。</p></div>
    </div>
    <el-alert
      v-if="!status.available"
      type="warning"
      :closable="false"
      show-icon
      :title="status.unavailable_reason || '充值功能当前不可用'"
      description="在线充值不可用时，初始赠送和管理员手工充值、手工赠送仍可正常使用。"
      style="margin-bottom: 14px"
    />
    <div class="table-panel" v-loading="loading">
      <el-form label-position="top">
        <el-form-item label="启用在线充值">
          <el-switch v-model="form.enabled" />
        </el-form-item>
        <div class="form-cols">
          <el-form-item label="收款商户" required>
            <el-select v-model="form.collector_merchant_id" filterable style="width: 100%" placeholder="请选择已启用商户">
              <el-option v-for="item in merchants" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="收款应用" required>
            <el-select v-model="form.collector_app_id" filterable style="width: 100%" placeholder="请选择应用">
              <el-option v-for="item in apps" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="预设充值金额（元）">
          <div class="preset-list">
            <div v-for="(item, index) in form.presets" :key="index" class="preset-item">
              <el-input-number v-model="form.presets[index]" :min="1" :max="10000" :precision="0" :step="50" />
              <el-button link type="danger" @click="removePreset(index)">删除</el-button>
            </div>
            <el-button @click="addPreset" :disabled="form.presets.length >= 20">添加预设金额</el-button>
          </div>
        </el-form-item>
        <el-form-item label="允许自定义金额">
          <el-switch v-model="form.custom_amount_enabled" />
        </el-form-item>
        <div class="form-cols" v-if="form.custom_amount_enabled">
          <el-form-item label="自定义最小金额（元）">
            <el-input-number v-model="form.min_yuan" :min="1" :max="10000" :precision="0" style="width: 100%" />
          </el-form-item>
          <el-form-item label="自定义最大金额（元）">
            <el-input-number v-model="form.max_yuan" :min="1" :max="10000" :precision="0" style="width: 100%" />
          </el-form-item>
        </div>
        <el-button type="primary" :loading="saving" @click="save">保存设置</el-button>
      </el-form>
    </div>
  </div>
</template>

<style scoped>
.preset-list { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.preset-item { display: flex; align-items: center; gap: 4px; }
</style>
