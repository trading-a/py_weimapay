<template>
  <div class="page-container">
    <div class="page-header"><div><h2>支付渠道</h2><p>修改启用状态会重新发布所有商户应用配置；已有订单不受影响。</p></div></div>
    <el-alert type="info" :closable="false" show-icon title="测试渠道不会产生真实扣款；个人收款码由商户上传码并由监控端 AppPush 确认到账。两者都不是持牌收单渠道。" style="margin-bottom: 16px" />
    <div v-loading="loading" class="channel-grid">
      <el-card v-for="c in rows" :key="c.id" shadow="never">
        <div class="channel-head"><b>{{ c.display_name }}</b><el-tag :type="c.enabled ? 'success' : 'info'">{{ c.enabled ? '已启用' : '已停用' }}</el-tag></div>
        <code>{{ c.code }}</code>
        <div class="meta"><span>渠道类型</span><b>{{ c.channel_type || '—' }}</b></div>
        <div class="meta"><span>适配器</span><el-select :model-value="c.provider" size="small" style="width: 180px" @change="(value: string) => setProvider(c, value)"><el-option label="TestProvider（测试）" value="test" /><el-option label="PersonalQrProvider（个人收款码）" value="personal_qr" /></el-select></div>
        <div class="meta"><span>渠道费率</span><b>{{ c.fee_bps }} bps</b></div>
        <el-button :type="c.enabled ? 'default' : 'primary'" style="margin-top: 14px; width: 100%" @click="toggle(c)">{{ c.enabled ? '停用渠道' : '启用渠道' }}</el-button>
      </el-card>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { http } from '@/api/request'

const rows = ref<any[]>([])
const loading = ref(false)
async function load() {
  loading.value = true
  try { rows.value = await http.get<any[]>('/payment-admin/channels') } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
async function toggle(item: any) {
  try {
    await ElMessageBox.confirm(item.enabled ? `停用“${item.display_name}”后，新订单将不再使用该渠道。确认？` : `确认启用“${item.display_name}”？`, '调整支付渠道', { type: 'warning' })
    await http.patch(`/payment-admin/channels/${item.id}`, { enabled: !item.enabled })
    ElMessage.success(item.enabled ? '渠道已停用' : '渠道已启用')
    await load()
  } catch (e: any) { if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || '操作失败') }
}
async function setProvider(item: any, provider: string) {
  if (provider === item.provider) return
  try {
    await ElMessageBox.confirm(`将“${item.display_name}”切换为${provider === 'personal_qr' ? '个人收款码（监控端确认）' : '测试渠道'}？已有订单不受影响，新订单将使用新适配器。`, '调整支付渠道适配器', { type: 'warning' })
    await http.patch(`/payment-admin/channels/${item.id}`, { provider })
    ElMessage.success('渠道适配器已更新')
    await load()
  } catch (e: any) { if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || '操作失败') }
}
onMounted(load)
</script>

<style scoped>
.channel-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 15px; }
.channel-head { display: flex; justify-content: space-between; align-items: center; font-size: 17px; margin-bottom: 6px; }
.channel-grid code { color: #8a958d; }
.meta { display: flex; justify-content: space-between; border-top: 1px solid #eef0ec; padding: 9px 0; font-size: 13px; color: #77827a; }
.meta b { color: #273d33; }
@media (max-width: 1000px) { .channel-grid { grid-template-columns: 1fr 1fr; } }
</style>
