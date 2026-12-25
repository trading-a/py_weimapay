<template>
  <div class="page-container">
    <div class="page-header">
      <div><h2>二维码资产</h2><p>平台管理员可维护所有商户的二维码图片和识别信息；每张二维码必须且只能归属一个应用。启用且填写了支付内容的码会用于新订单的托管收银台，支付单会记录所选二维码 ID 和名称快照。</p></div>
      <el-button type="primary" :disabled="scope.apps.value.find((app) => app.public_id === scope.appPublicId.value)?.status === 'disabled'" title="停用应用不能新增二维码" @click="openCreate">新增二维码</el-button>
    </div>
    <el-alert type="info" :closable="false" show-icon title="识别结果只用于资产核对，不用于支付确认；支付仍以正式渠道验签结果为准。" style="margin-bottom: 14px" />
    <div class="search-panel">
      <el-input v-model="filters.q" clearable placeholder="名称 / 内容 / 备注" style="width: 220px" @keyup.enter="load" />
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
      <el-select v-model="filters.status" clearable placeholder="全部状态" style="width: 120px"><el-option label="启用中" value="active" /><el-option label="已停用" value="disabled" /></el-select>
      <el-button type="primary" @click="load">查询</el-button>
    </div>
    <div class="table-panel">
      <el-table :data="rows" v-loading="loading" empty-text="暂无二维码资产">
        <el-table-column label="图片" width="90"><template #default="{ row }"><el-image :src="imageUrls[row.id]" fit="contain" style="width: 58px; height: 58px; border: 1px solid #eef0ed; border-radius: 6px" :preview-src-list="imageUrls[row.id] ? [imageUrls[row.id]] : []" preview-teleported /></template></el-table-column>
        <el-table-column label="名称 / 商户" min-width="205"><template #default="{ row }"><b>{{ row.name }}</b><div class="sub">{{ row.merchant_name }} · {{ row.qr_id }}</div></template></el-table-column>
        <el-table-column label="应用归属" min-width="125"><template #default="{ row }"><el-tag type="success" size="small">{{ row.app_name }}</el-tag></template></el-table-column>
        <el-table-column label="渠道 / 金额" width="150"><template #default="{ row }">{{ channelLabel(row.channel) }}<div class="sub">{{ row.amount_mode === 'fixed' ? `固定 ${money(row.fixed_amount)}` : '不限金额' }}</div></template></el-table-column>
        <el-table-column label="二维码内容 / 识别" min-width="230"><template #default="{ row }"><div class="ellipsis" :title="row.content">{{ row.content || row.decoded_text || '未识别' }}</div><div class="sub ellipsis" :title="row.ocr_text">{{ row.ocr_text || '—' }}</div></template></el-table-column>
        <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'">{{ row.status === 'active' ? '启用中' : '已停用' }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="210" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openEdit(row)">编辑</el-button>
            <el-button type="primary" link @click="recognize(row)">识别</el-button>
            <el-button type="primary" link @click="toggle(row)">{{ row.status === 'active' ? '停用' : '启用' }}</el-button>
            <el-button type="danger" link @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="dialog.visible" :title="dialog.editingId ? '编辑二维码' : '新增二维码'" width="620px" destroy-on-close>
      <el-form label-position="top">
        <el-form-item label="二维码图片" :required="!dialog.editingId">
          <el-upload :auto-upload="false" :limit="1" accept="image/png,image/jpeg,image/webp" :on-change="onFile" :on-remove="() => (dialog.file = null)" :file-list="dialog.fileList">
            <el-button>选择图片</el-button><template #tip><span class="muted"> PNG / JPEG / WebP，最大 2MB。{{ dialog.editingId ? '不选择则保留原图。' : '' }}</span></template>
          </el-upload>
          <el-image v-if="dialog.preview" :src="dialog.preview" fit="contain" style="width: 90px; height: 90px; margin-top: 8px; border: 1px solid #eee; border-radius: 6px" />
        </el-form-item>
        <div class="form-cols">
          <el-form-item label="所属商户" required><el-select v-model="dialog.form.merchant_id" :disabled="!!dialog.editingId" style="width: 100%" @change="onDialogMerchant"><el-option v-for="m in scope.merchants.value" :key="m.id" :label="m.name" :value="m.id" /></el-select></el-form-item>
          <el-form-item label="支付渠道"><el-select v-model="dialog.form.channel" style="width: 100%"><el-option v-for="c in channels" :key="c.code" :label="c.display_name" :value="c.code" /></el-select></el-form-item>
        </div>
        <el-form-item label="应用归属" required>
          <el-select v-model="dialog.form.app_owner" style="width: 100%">
            <el-option value="" disabled label="请选择所属应用" />
            <el-option v-for="app in dialogApps" :key="app.public_id" :label="app.status === 'disabled' ? `${app.name}（已停用）` : app.name" :value="app.public_id" :disabled="app.status === 'disabled' && (!dialog.editingId || app.public_id !== dialog.originalOwner)" />
          </el-select>
          <div class="muted" style="margin-top: 5px">应用必须属于所属商户；调整归属会要求确认并记录审计。</div>
        </el-form-item>
        <el-form-item label="二维码名称" required><el-input v-model="dialog.form.name" maxlength="100" /></el-form-item>
        <div class="form-cols">
          <el-form-item label="金额类型"><el-select v-model="dialog.form.amount_mode" style="width: 100%"><el-option label="不限金额" value="any" /><el-option label="固定金额" value="fixed" /></el-select></el-form-item>
          <el-form-item v-if="dialog.form.amount_mode === 'fixed'" label="固定金额（元）"><el-input v-model="dialog.form.fixed_amount_yuan" placeholder="0.00" /></el-form-item>
        </div>
        <el-form-item label="二维码内容 / 链接"><el-input v-model="dialog.form.content" type="textarea" :rows="2" maxlength="4000" placeholder="留空时保存后自动填入解析结果" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="dialog.form.remark" maxlength="300" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog.visible = false">取消</el-button><el-button type="primary" :loading="dialog.saving" @click="save">保存{{ dialog.editingId ? '修改' : '并识别' }}</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { http } from '@/api/request'
import { channelLabel, money } from '@/utils/payment'
import BusinessScopeFilter from '@/components/BusinessScopeFilter.vue'
import { useBusinessScope } from '@/composables/useBusinessScope'

const rows = ref<any[]>([])
const channels = ref<any[]>([])
const dialogApps = ref<any[]>([])
const imageUrls = reactive<Record<number, string>>({})
const loading = ref(false)
const filters = reactive({ q: '', status: '' })
const dialog = reactive<any>({ visible: false, editingId: null, file: null, fileList: [], preview: '', saving: false, form: {} })

function defaults() {
  return { merchant_id: scope.merchantId.value || scope.merchants.value[0]?.id, app_owner: scope.appPublicId.value || '', channel: channels.value[0]?.code || 'wechat_qr', name: '', amount_mode: 'any', fixed_amount_yuan: '', content: '', remark: '' }
}
function clearImages() {
  for (const url of Object.values(imageUrls)) URL.revokeObjectURL(url)
  for (const key of Object.keys(imageUrls)) delete imageUrls[Number(key)]
}
async function loadImages(list: any[]) {
  for (const row of list) {
    if (!row.id) continue
    try {
      const blob = await http.get<Blob>(`/payment-admin/qrcodes/${row.id}/image`, { responseType: 'blob' })
      if (blob) imageUrls[row.id] = URL.createObjectURL(blob)
    } catch { /* 单张图片读取失败不影响列表 */ }
  }
}
async function load() {
  loading.value = true
  try {
    const params: any = { q: filters.q || undefined, status: filters.status || undefined, ...scope.scopeParams.value }
    rows.value = await http.get<any[]>('/payment-admin/qrcodes', { params })
    clearImages()
    await loadImages(rows.value)
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
async function loadDialogApps(merchantId?: number) {
  if (!merchantId) { dialogApps.value = []; return }
  try {
    dialogApps.value = await http.get<any[]>('/payment-admin/app-options', { params: { merchant_id: merchantId } })
  } catch { dialogApps.value = [] }
}
async function onDialogMerchant(merchantId: number) {
  await loadDialogApps(merchantId)
  dialog.form.app_owner = ''
}
async function openCreate() {
  const form = defaults()
  await loadDialogApps(form.merchant_id)
  if (form.app_owner && !dialogApps.value.some((app) => app.public_id === form.app_owner && app.status === 'active')) form.app_owner = ''
  Object.assign(dialog, { visible: true, editingId: null, originalOwner: '', file: null, fileList: [], preview: '', saving: false, form })
}
async function openEdit(row: any) {
  await loadDialogApps(row.merchant_id)
  Object.assign(dialog, {
    visible: true, editingId: row.id, originalOwner: row.app_public_id || '', file: null, fileList: [], preview: imageUrls[row.id] || '', saving: false,
    form: { merchant_id: row.merchant_id, app_owner: row.app_public_id || '', channel: row.channel, name: row.name, amount_mode: row.amount_mode, fixed_amount_yuan: row.fixed_amount ? (row.fixed_amount / 100).toFixed(2) : '', content: row.content || '', remark: row.remark || '' },
  })
}
function onFile(file: any) {
  if (file.raw.size > 2 * 1024 * 1024) { ElMessage.warning('二维码图片不能超过 2MB'); dialog.fileList = []; dialog.file = null; return }
  dialog.file = file.raw
  dialog.fileList = [file]
  dialog.preview = URL.createObjectURL(file.raw)
}
function formData() {
  const fd = new FormData()
  fd.append('name', dialog.form.name)
  fd.append('channel', dialog.form.channel)
  fd.append('amount_mode', dialog.form.amount_mode)
  fd.append('fixed_amount_yuan', dialog.form.amount_mode === 'fixed' ? dialog.form.fixed_amount_yuan : '')
  fd.append('content', dialog.form.content || '')
  fd.append('remark', dialog.form.remark || '')
  fd.append('app_public_id', dialog.form.app_owner)
  return fd
}
async function save() {
  if (!dialog.form.name?.trim()) { ElMessage.warning('请填写二维码名称'); return }
  if (!dialog.form.app_owner) { ElMessage.warning('请选择所属应用'); return }
  if (!dialog.editingId && !dialog.file) { ElMessage.warning('请选择二维码图片'); return }
  if (!dialog.editingId && !dialog.form.merchant_id) { ElMessage.warning('请选择所属商户'); return }
  dialog.saving = true
  try {
    if (!dialog.editingId) {
      const fd = formData(); fd.append('merchant_id', String(dialog.form.merchant_id)); fd.append('file', dialog.file)
      const res = await http.post<any>('/payment-admin/qrcodes', fd)
      if (res.recognition?.warning) ElMessage.warning(res.recognition.warning)
      else ElMessage.success(res.qrcode?.decoded_text ? '二维码已保存并识别出内容' : '二维码已保存')
    } else {
      const payload: any = { name: dialog.form.name.trim(), channel: dialog.form.channel, amount_mode: dialog.form.amount_mode, content: dialog.form.content, remark: dialog.form.remark, app_public_id: dialog.form.app_owner }
      if (dialog.form.amount_mode === 'fixed') payload.fixed_amount = Math.round(Number(dialog.form.fixed_amount_yuan) * 100)
      if (dialog.form.app_owner !== dialog.originalOwner) {
        const oldName = dialogApps.value.find((app) => app.public_id === dialog.originalOwner)?.name || '原应用'
        const newName = dialogApps.value.find((app) => app.public_id === dialog.form.app_owner)?.name || '新应用'
        await ElMessageBox.confirm(`确定将二维码“${dialog.form.name.trim()}”从“${oldName}”转移到“${newName}”吗？`, '确认修改归属', { type: 'warning', confirmButtonText: '确认转移', cancelButtonText: '取消' })
      }
      await http.patch(`/payment-admin/qrcodes/${dialog.editingId}`, payload)
      if (dialog.file) { const fd = new FormData(); fd.append('file', dialog.file); await http.post(`/payment-admin/qrcodes/${dialog.editingId}/image`, fd) }
      ElMessage.success('二维码已更新')
    }
    dialog.visible = false
    await load()
  } catch (e: any) { if (e !== 'cancel' && e !== 'close') ElMessage.error(e?.message || '保存失败') } finally { dialog.saving = false }
}
async function recognize(row: any) {
  try { await http.post(`/payment-admin/qrcodes/${row.id}/recognize`); ElMessage.success('已重新识别'); await load() } catch (e) { ElMessage.error((e as Error).message) }
}
async function toggle(row: any) {
  try { await http.patch(`/payment-admin/qrcodes/${row.id}`, { status: row.status === 'active' ? 'disabled' : 'active' }); await load() } catch (e) { ElMessage.error((e as Error).message) }
}
async function remove(row: any) {
  try {
    await ElMessageBox.confirm(`确定删除二维码“${row.name}”吗？`, '删除二维码', { type: 'warning' })
    await http.delete(`/payment-admin/qrcodes/${row.id}`)
    ElMessage.success('二维码已删除')
    await load()
  } catch (e: any) { if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || '操作失败') }
}
const scope = useBusinessScope(load)

onMounted(async () => {
  try {
    const channelRes = await http.get<any[]>('/payment-admin/channels')
    channels.value = channelRes
  } catch { /* 查询报错会在列表加载时提示 */ }
})
onBeforeUnmount(clearImages)
</script>

<style scoped>
.sub { font-size: 11px; color: #939c96; margin-top: 3px; }
.ellipsis { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 230px; }
.form-cols { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
</style>
