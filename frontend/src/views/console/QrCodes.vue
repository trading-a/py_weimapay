<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../../api/http'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { useAuthStore } from '../../stores/auth'
import { channelName, dt, money } from '../../utils/format'

const auth = useAuthStore()
const items = ref<any[]>([])
const summary = ref({ total: 0, active: 0, fixed: 0, recognized: 0 })
const channels = ref<any[]>([])
const loading = ref(false)
const filters = reactive({ q: '', channel: '', status: '' })
const dialogOpen = ref(false)
const editingId = ref<number | null>(null)
const editingOwner = ref('')
const saving = ref(false)
const busyId = ref<number | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const selectedFile = ref<File | null>(null)
const previewUrl = ref('')
const canManage = computed(() => auth.can('merchant:qrcodes:manage'))
const defaults = () => ({
  merchant_id: '', name: '', channel: 'wechat_qr', amount_mode: 'any',
  fixed_amount_yuan: '', content: '', remark: '', app_owner: '',
})
const form = reactive(defaults())

async function load() {
  loading.value = true
  try {
    const params: any = { ...scope.scopeParams }
    if (filters.q.trim()) params.q = filters.q.trim()
    if (filters.channel) params.channel = filters.channel
    if (filters.status) params.status = filters.status
    const res = await http.get('/console/qrcodes', { params }) as any
    items.value = res.items
    summary.value = res.summary
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function search() { load() }
function resetFilters() { Object.assign(filters, { q: '', channel: '', status: '' }); load() }
function clearPreview() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
}
function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] || null
  clearPreview()
  selectedFile.value = file
  if (file) {
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      ElMessage.warning('请选择 PNG、JPEG 或 WebP 图片')
      selectedFile.value = null; input.value = ''; return
    }
    if (file.size > 2 * 1024 * 1024) {
      ElMessage.warning('二维码图片不能超过 2MB')
      selectedFile.value = null; input.value = ''; return
    }
    previewUrl.value = URL.createObjectURL(file)
  }
}
function openCreate() {
  Object.assign(form, defaults())
  form.app_owner = scope.selectedPublicId || ''
  form.merchant_id = String(auth.merchant?.id || '')
  editingId.value = null
  editingOwner.value = ''
  selectedFile.value = null
  clearPreview()
  if (fileInput.value) fileInput.value.value = ''
  dialogOpen.value = true
}
function openEdit(item: any) {
  Object.assign(form, {
    merchant_id: String(item.merchant_id),
    name: item.name, channel: item.channel, amount_mode: item.amount_mode,
    fixed_amount_yuan: item.fixed_amount ? (item.fixed_amount / 100).toFixed(2) : '',
    content: item.content || '', remark: item.remark || '',
    app_owner: item.app_public_id || '',
  })
  editingId.value = item.id
  editingOwner.value = item.app_public_id || ''
  selectedFile.value = null
  clearPreview()
  if (fileInput.value) fileInput.value.value = ''
  dialogOpen.value = true
}
function validate(): boolean {
  if (!form.name.trim()) { ElMessage.warning('请填写二维码名称'); return false }
  if (!form.app_owner) { ElMessage.warning('请选择所属应用'); return false }
  if (!editingId.value && !selectedFile.value) { ElMessage.warning('请选择二维码图片'); return false }
  if (form.amount_mode === 'fixed') {
    const n = Number(form.fixed_amount_yuan)
    if (!Number.isFinite(n) || n <= 0) { ElMessage.warning('请填写正确的固定金额'); return false }
  }
  return true
}
async function save() {
  if (!validate()) return
  saving.value = true
  try {
    if (!editingId.value) {
      const fd = new FormData()
      fd.append('file', selectedFile.value as File)
      fd.append('name', form.name.trim())
      fd.append('channel', form.channel)
      fd.append('amount_mode', form.amount_mode)
      fd.append('fixed_amount_yuan', form.amount_mode === 'fixed' ? form.fixed_amount_yuan : '')
      fd.append('content', form.content.trim())
      fd.append('remark', form.remark.trim())
      fd.append('app_public_id', form.app_owner)
      const res = await http.post('/console/qrcodes', fd) as any
      dialogOpen.value = false
      if (res.recognition?.warning) ElMessage.warning(res.recognition.warning)
      else ElMessage.success(res.qrcode.decoded_text ? '二维码已上传并识别出内容' : '二维码已保存')
    } else {
      const payload: any = {
        name: form.name.trim(), channel: form.channel, amount_mode: form.amount_mode,
        content: form.content.trim(), remark: form.remark.trim(),
        app_public_id: form.app_owner,
      }
      if (form.amount_mode === 'fixed') payload.fixed_amount = Math.round(Number(form.fixed_amount_yuan) * 100)
      if (form.app_owner !== editingOwner.value) {
        const oldName = scope.apps.find((app) => app.public_id === editingOwner.value)?.name || '原应用'
        const newName = scope.apps.find((app) => app.public_id === form.app_owner)?.name || '新应用'
        await ElMessageBox.confirm(`确定将二维码“${form.name.trim()}”从“${oldName}”转移到“${newName}”吗？`, '确认修改归属', { type: 'warning', confirmButtonText: '确认转移', cancelButtonText: '取消' })
      }
      await http.patch(`/console/qrcodes/${editingId.value}`, payload)
      let recognition: any = null
      if (selectedFile.value) {
        const fd = new FormData(); fd.append('file', selectedFile.value)
        const res = await http.post(`/console/qrcodes/${editingId.value}/image`, fd) as any
        recognition = res.recognition
      }
      dialogOpen.value = false
      if (recognition?.warning) ElMessage.warning(recognition.warning)
      else ElMessage.success(selectedFile.value ? '二维码与识别结果已更新' : '二维码信息已保存')
    }
    await load()
  } catch (e: any) { if (e !== 'cancel' && e !== 'close') ElMessage.error(e?.message || '保存失败') } finally { saving.value = false }
}
async function recognize(item: any) {
  busyId.value = item.id
  try {
    const res = await http.post(`/console/qrcodes/${item.id}/recognize`) as any
    const r = res.recognition
    if (r?.warning) ElMessage.warning(r.warning)
    else if (r?.decoded_text || r?.ocr_text) ElMessage.success(r.decoded_text ? `已识别二维码内容：${r.decoded_text.slice(0, 48)}` : '已完成文字识别')
    else ElMessage.warning('未识别到内容，可手动填写二维码内容')
    await load()
  } catch (e) { ElMessage.error((e as Error).message) } finally { busyId.value = null }
}
async function toggle(item: any) {
  try { await http.patch(`/console/qrcodes/${item.id}`, { status: item.status === 'active' ? 'disabled' : 'active' }); await load() } catch (e) { ElMessage.error((e as Error).message) }
}
async function remove(item: any) {
  try {
    await ElMessageBox.confirm(`确定删除二维码“${item.name}”吗？删除后不会影响已经完成的支付。`, '删除二维码', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
    await http.delete(`/console/qrcodes/${item.id}`)
    ElMessage.success('二维码已删除')
    await load()
  } catch (e: any) { if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || '删除失败') }
}
const scope = useScopedLoader(load)

onMounted(async () => {
  try {
    const ch = await http.get('/console/channels') as any
    channels.value = ch.items
    if (channels.value.length && !form.channel) form.channel = channels.value[0].code
  } catch { /* optional */ }
})
onBeforeUnmount(clearPreview)
</script>

<template>
  <div class="qr-page">
    <div class="page-head">
      <div><span class="eyebrow">QR asset library</span><h1>二维码管理</h1><p>当前范围：{{ scope.scopeLabel }}。每张二维码只属于一个应用，集中维护图片、金额类型和识别内容。</p></div>
      <div class="actions"><button v-if="canManage" class="btn btn-primary btn-sm" :disabled="scope.selectedApp?.status === 'disabled'" :title="scope.selectedApp?.status === 'disabled' ? '停用应用不能新增二维码' : ''" @click="openCreate">＋ 新增二维码</button></div>
    </div>
    <div class="callout info" style="margin-bottom:16px"><span>i</span><div>二维码作为展示与运营资产管理。识别结果和 OCR 文字只供核对，<strong>平台不会用截图 OCR 或二维码内容自动确认到账</strong>；支付状态仍以正式渠道验签结果或查询为准。</div></div>
    <div class="qr-summary">
      <div><span>全部二维码</span><b>{{ summary.total }}</b></div>
      <div><span>启用中</span><b>{{ summary.active }}</b></div>
      <div><span>固定金额</span><b>{{ summary.fixed }}</b></div>
      <div><span>已识别内容</span><b>{{ summary.recognized }}</b></div>
    </div>
    <section class="panel">
      <div class="toolbar">
        <form class="filters" @submit.prevent="search">
          <div class="search-input"><input v-model="filters.q" placeholder="名称、内容或备注" /></div>
          <select v-model="filters.channel" class="field-select" style="width:130px" @change="search"><option value="">全部渠道</option><option v-for="c in channels" :key="c.code" :value="c.code">{{ c.display_name }}</option></select>
          <select v-model="filters.status" class="field-select" style="width:110px" @change="search"><option value="">全部状态</option><option value="active">启用中</option><option value="disabled">已停用</option></select>
          <button class="btn btn-sm btn-primary">筛选</button>
          <button type="button" class="btn btn-quiet btn-sm" @click="resetFilters">重置</button>
        </form>
        <span class="spacer"></span><span class="muted" style="font-size:11px">显示 {{ items.length }} 个</span>
      </div>
      <div class="qr-grid" v-loading="loading">
        <article v-for="qr in items" :key="qr.id" class="qr-card">
          <div class="qr-image-wrap" :class="{ off: qr.status !== 'active' }" title="点击图片放大查看">
            <el-image
              class="qr-preview"
              :src="qr.image_url"
              :alt="qr.name"
              fit="contain"
              :preview-src-list="[qr.image_url]"
              preview-teleported
              hide-on-click-modal
            />
            <span class="qr-status" :class="qr.status">{{ qr.status === 'active' ? '启用中' : '已停用' }}</span>
          </div>
          <div class="qr-body">
            <div class="qr-title-row"><h3>{{ qr.name }}</h3><span class="qr-channel" :class="qr.channel">{{ channelName(qr.channel) }}</span></div>
            <div class="qr-owner">归属 {{ qr.app_name }}</div>
            <div class="qr-meta"><span>{{ qr.amount_mode === 'fixed' ? `固定 ${money(qr.fixed_amount)}` : '不限金额' }}</span><span>更新 {{ dt(qr.updated_at) }}</span></div>
            <div class="qr-content">
              <template v-if="qr.content"><small>二维码内容</small><code :title="qr.content">{{ qr.content }}</code></template>
              <template v-else-if="qr.decoded_text"><small>自动解析</small><code :title="qr.decoded_text">{{ qr.decoded_text }}</code></template>
              <template v-else><small>二维码内容</small><span class="not-recognized">尚未识别，可编辑手动填写</span></template>
            </div>
            <div class="qr-ocr" v-if="qr.ocr_text"><span>OCR</span><p :title="qr.ocr_text">{{ qr.ocr_text }}</p></div>
            <div class="qr-actions" v-if="canManage">
              <button class="btn btn-ghost btn-sm" @click="openEdit(qr)">编辑</button>
              <button class="btn btn-quiet btn-sm" :disabled="busyId === qr.id" @click="recognize(qr)">{{ busyId === qr.id ? '识别中…' : '重新识别' }}</button>
              <button class="btn btn-quiet btn-sm" @click="toggle(qr)">{{ qr.status === 'active' ? '停用' : '启用' }}</button>
              <button class="btn btn-quiet btn-sm danger-text" @click="remove(qr)">删除</button>
            </div>
          </div>
        </article>
        <div v-if="!loading && !items.length" class="empty qr-empty"><strong>还没有二维码</strong>当前范围“{{ scope.scopeLabel }}”内没有匹配的二维码。上传图片后自动解析内容并尝试 OCR。</div>
      </div>
    </section>

    <el-dialog v-model="dialogOpen" :title="editingId ? '编辑二维码' : '新增二维码'" width="650px" :close-on-click-modal="false">
      <form class="form-grid" @submit.prevent="save">
        <div class="field full upload-field">
          <label>二维码图片 {{ editingId ? '（不选择则保留原图）' : '*' }}</label>
          <div class="upload-row">
            <div class="upload-preview">
              <img v-if="previewUrl" :src="previewUrl" alt="待上传二维码" />
              <span v-else-if="editingId">{{ '当前图片' }}</span>
              <span v-else>PNG / JPG</span>
            </div>
            <div class="upload-control">
              <button type="button" class="btn btn-ghost btn-sm" @click="fileInput?.click()">{{ selectedFile ? '更换图片' : '选择图片' }}</button>
              <span class="muted">{{ selectedFile ? selectedFile.name : '支持 PNG、JPEG、WebP，最大 2MB' }}</span>
              <input ref="fileInput" type="file" accept="image/png,image/jpeg,image/webp" hidden @change="onFileChange" />
              <small class="muted">上传后自动解析二维码内容并调用 OCR 服务。</small>
            </div>
          </div>
        </div>
        <div class="field"><label>二维码名称 *</label><input v-model="form.name" class="field-input" maxlength="100" placeholder="例如：门店微信收款码" /></div>
        <div class="field"><label>所属应用 *</label><select v-model="form.app_owner" class="field-select" :disabled="!editingId && Boolean(scope.selectedPublicId)"><option value="" disabled>请选择所属应用</option><option v-for="app in scope.apps" :key="app.public_id" :value="app.public_id" :disabled="app.status === 'disabled' && (!editingId || app.public_id !== editingOwner)">{{ app.name }}{{ app.status === 'disabled' ? '（已停用）' : '' }}</option></select><div class="hint">每张二维码只归属一个应用；修改归属会记录审计。</div></div>
        <div class="field"><label>支付渠道</label><select v-model="form.channel" class="field-select"><option v-for="c in channels" :key="c.code" :value="c.code">{{ c.display_name }}</option></select></div>
        <div class="field"><label>金额类型</label><select v-model="form.amount_mode" class="field-select"><option value="any">不限金额</option><option value="fixed">固定金额</option></select></div>
        <div class="field" v-if="form.amount_mode === 'fixed'"><label>固定金额（元）</label><input v-model="form.fixed_amount_yuan" class="field-input" inputmode="decimal" placeholder="0.00" /></div>
        <div class="field full"><label>二维码内容 / 支付链接</label><textarea v-model="form.content" class="field-input" maxlength="4000" placeholder="留空时，上传后会自动填入解析出的二维码内容；也可以手动维护"></textarea><div class="hint">内容仅用于展示和核对，不是付款到账的依据。</div></div>
        <div class="field full"><label>备注</label><input v-model="form.remark" class="field-input" maxlength="300" placeholder="例如：前台门店使用" /></div>
        <div class="full form-actions"><button type="button" class="btn btn-ghost" @click="dialogOpen=false">取消</button><button class="btn btn-primary" :disabled="saving">{{ saving ? '上传并识别中…' : (editingId ? '保存修改' : '保存并识别') }}</button></div>
      </form>
    </el-dialog>
  </div>
</template>

<style scoped>
.qr-summary { display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-bottom:15px; }
.qr-summary > div { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px 16px; display:flex; align-items:baseline; justify-content:space-between; }
.qr-summary span { color:var(--muted); font-size:11px; }.qr-summary b { font-family:Georgia,serif; font-size:23px; font-weight:500; }
.qr-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:15px; padding:19px; min-height:150px; }
.qr-card { display:flex; flex-direction:column; background:#fbfaf4; border:1px solid var(--line); border-radius:15px; overflow:hidden; transition:transform .18s, box-shadow .18s; }
.qr-card:hover { transform:translateY(-2px); box-shadow:0 14px 28px rgba(36,48,38,.08); }
.qr-image-wrap { height:190px; position:relative; background:repeating-conic-gradient(#f1f0e8 0% 25%, #faf9f4 0% 50%) 50% / 18px 18px; display:grid; place-items:center; border-bottom:1px solid var(--line); }
.qr-preview { width:150px; height:150px; background:#fff; padding:8px; border-radius:10px; box-shadow:0 6px 16px rgba(30,50,35,.08); cursor:zoom-in; transition:filter .2s; }
.qr-preview :deep(img) { width:100%; height:100%; object-fit:contain; }
.qr-image-wrap.off .qr-preview { filter:grayscale(.75); opacity:.55; }
.qr-status { position:absolute; top:11px; right:11px; border-radius:99px; padding:4px 9px; background:#e5f0e6; color:#1c6a4b; font-size:10px; font-weight:650; }
.qr-status.disabled { background:#e9e9e2; color:#727d74; }
.qr-body { padding:16px 17px 14px; flex:1; display:flex; flex-direction:column; }
.qr-title-row { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; }
.qr-title-row h3 { margin:0; font-family:var(--serif); font-size:19px; line-height:1.4; font-weight:600; letter-spacing:-.02em; }
.qr-channel { flex:0 0 auto; background:#e6efe8; color:#226048; font-size:10px; font-weight:650; padding:4px 7px; border-radius:5px; }.qr-channel.alipay_qr { background:#e6eef6; color:#2b5e88; }
.qr-owner { display:inline-flex; align-self:flex-start; margin-top:7px; padding:3px 7px; border-radius:5px; background:#edf3ec; color:#3f6a52; font-size:10px; font-weight:600; }
.qr-merchant { color:#7c867e; font-size:10px; margin-top:5px; }
.qr-meta { display:flex; justify-content:space-between; gap:8px; color:var(--muted); font-size:10px; padding:12px 0 10px; margin-bottom:10px; border-bottom:1px solid #eceae0; }
.qr-content small { display:block; font-size:9px; color:#8d978f; margin-bottom:4px; }
.qr-content code { display:block; background:#f0efe6; border-radius:6px; padding:7px 8px; font-family:Consolas,monospace; font-size:10px; color:#41594b; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.not-recognized { display:block; background:#f6eee0; color:#8b6c42; border-radius:6px; padding:7px 8px; font-size:10px; }
.qr-ocr { display:flex; gap:6px; align-items:flex-start; margin-top:9px; }.qr-ocr > span { font-size:8px; background:#e9e8de; color:#78837a; border-radius:4px; padding:2px 4px; margin-top:1px; flex:0 0 auto; }.qr-ocr p { margin:0; color:#7e8880; font-size:10px; line-height:1.6; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
.qr-actions { display:flex; flex-wrap:wrap; gap:4px; margin-top:auto; padding-top:14px; }
.qr-actions .btn-sm { padding:6px 8px; font-size:10px; }.danger-text { color:var(--danger); }.qr-actions .btn-quiet { padding-left:7px; padding-right:7px; }
.qr-empty { grid-column:1/-1; min-height:260px; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:7px; line-height:1.8; max-width:460px; margin:auto; }
.upload-row { display:flex; gap:15px; align-items:center; border:1px dashed #cfd3c8; border-radius:12px; padding:12px; background:#fbfaf5; }
.upload-preview { width:85px; height:85px; flex:0 0 auto; border-radius:9px; background:#f0efe7; display:grid; place-items:center; color:#8e998f; font-size:10px; overflow:hidden; }.upload-preview img{width:100%;height:100%;object-fit:contain;background:#fff}
.upload-control { display:flex; flex-direction:column; align-items:flex-start; gap:6px; font-size:11px; }.upload-control small{font-size:10px}
.form-actions { display:flex; justify-content:flex-end; gap:8px; padding-top:5px; }
@media(max-width:1100px){.qr-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:760px){.qr-grid{grid-template-columns:1fr;padding:13px}.qr-summary{grid-template-columns:repeat(2,1fr)}.qr-image-wrap{height:175px}}
</style>
