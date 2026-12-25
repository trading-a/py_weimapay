<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import ConsolePagination from '../../components/ConsolePagination.vue'
import { useClientPagination } from '../../composables/useClientPagination'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { useAuthStore } from '../../stores/auth'
import { channelName, dt, money } from '../../utils/format'

const auth = useAuthStore()
const allItems = ref<any[]>([])
const summary = ref({ total: 0, active: 0, fixed: 0, recognized: 0 })
const channels = ref<any[]>([])
const loading = ref(true)
const loaded = ref(false)
const loadFailed = ref(false)
const summaryLoading = ref(true)
const summaryLoaded = ref(false)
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
const { page, pageSize, total, items, resetPage } = useClientPagination(allItems)
let requestSeq = 0

async function load() {
  const seq = ++requestSeq
  loading.value = true
  loadFailed.value = false
  if (!summaryLoaded.value) summaryLoading.value = true
  try {
    const params: any = { ...scope.scopeParams }
    if (filters.q.trim()) params.q = filters.q.trim()
    if (filters.channel) params.channel = filters.channel
    if (filters.status) params.status = filters.status
    const res = await http.get('/console/qrcodes', { params }) as any
    if (seq !== requestSeq) return
    allItems.value = res.items || []
    summary.value = res.summary || summary.value
    loaded.value = true
    summaryLoaded.value = true
  } catch (e) {
    if (seq !== requestSeq) return
    if (!loaded.value) loadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    if (seq === requestSeq) {
      loading.value = false
      summaryLoading.value = false
    }
  }
}

function search() {
  resetPage()
  void load()
}

function resetFilters() {
  Object.assign(filters, { q: '', channel: '', status: '' })
  search()
}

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
      ElMessage.warning('请选择常见图片格式的二维码图片')
      selectedFile.value = null; input.value = ''; return
    }
    if (file.size > 2 * 1024 * 1024) {
      ElMessage.warning('二维码图片不能超过 2 兆')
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
        await ElMessageBox.confirm(
          `确定将二维码“${form.name.trim()}”从“${oldName}”转移到“${newName}”吗？`,
          '确认修改归属',
          { type: 'warning', confirmButtonText: '确认转移', cancelButtonText: '取消', customClass: 'console-message-box' },
        )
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
  } catch (e: any) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e?.message || '保存失败')
  } finally {
    saving.value = false
  }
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
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    busyId.value = null
  }
}

async function toggle(item: any) {
  try {
    await http.patch(`/console/qrcodes/${item.id}`, { status: item.status === 'active' ? 'disabled' : 'active' })
    await load()
  } catch (e) { ElMessage.error((e as Error).message) }
}

async function remove(item: any) {
  try {
    await ElMessageBox.confirm(
      `确定删除二维码“${item.name}”吗？删除后不会影响已经完成的支付。`,
      '删除二维码',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消', customClass: 'console-message-box' },
    )
    await http.delete(`/console/qrcodes/${item.id}`)
    ElMessage.success('二维码已删除')
    await load()
  } catch (e: any) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || '删除失败')
  }
}

const scope = useScopedLoader(async () => {
  resetPage()
  await load()
})

onMounted(async () => {
  try {
    const ch = await http.get('/console/channels') as any
    channels.value = ch.items || []
    if (channels.value.length && !form.channel) form.channel = channels.value[0].code
  } catch { /* 渠道列表读取失败时保留默认渠道 */ }
})
onBeforeUnmount(clearPreview)
</script>

<template>
  <div class="console-page">
    <ConsolePageHeader
      title="二维码管理"
      :description="`当前范围：${scope.scopeLabel}。每张二维码只属于一个应用；启用且填写了支付内容的码会用于新订单的托管收银台。`"
    >
      <template #actions>
        <el-button
          v-if="canManage"
          type="primary"
          :disabled="scope.selectedApp?.status === 'disabled'"
          :title="scope.selectedApp?.status === 'disabled' ? '停用应用不能新增二维码' : ''"
          @click="openCreate"
        >＋ 新增二维码</el-button>
      </template>
    </ConsolePageHeader>

    <el-alert
      class="console-alert"
      type="info"
      :closable="false"
      show-icon
      title="不限金额码优先用于收银台，固定金额码仅在订单金额完全相等时使用；修改只影响新订单，每笔支付单会永久记录下单时的二维码 ID 和名称。到账仍以支付渠道/监控端确认为准。"
    />

    <div v-if="loadFailed && !summaryLoaded" class="console-card">
      <div class="console-empty console-empty--small">
        <strong>二维码统计加载失败</strong>
        <span>请检查网络或稍后重试。</span>
        <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
      </div>
    </div>
    <section
      v-else
      v-loading="summaryLoading"
      element-loading-text="正在加载二维码统计…"
      class="console-metrics"
      :class="{ 'qr-metrics--pending': !summaryLoaded }"
    >
      <template v-if="summaryLoaded">
        <div class="console-metric console-metric--primary">
          <div class="console-metric__label">全部二维码</div>
          <div class="console-metric__value">{{ summary.total }}</div>
          <div class="console-metric__sub">当前范围全部二维码</div>
        </div>
        <div class="console-metric">
          <div class="console-metric__label">启用中</div>
          <div class="console-metric__value">{{ summary.active }}</div>
          <div class="console-metric__sub">当前可用的二维码</div>
        </div>
        <div class="console-metric">
          <div class="console-metric__label">固定金额</div>
          <div class="console-metric__value">{{ summary.fixed }}</div>
          <div class="console-metric__sub">已设置固定收款金额</div>
        </div>
        <div class="console-metric">
          <div class="console-metric__label">已识别内容</div>
          <div class="console-metric__value">{{ summary.recognized }}</div>
          <div class="console-metric__sub">已解析二维码内容</div>
        </div>
      </template>
    </section>

    <form class="console-search-panel" @submit.prevent="search">
      <div class="console-search-fields">
        <el-input
          v-model="filters.q"
          class="console-search-keyword"
          clearable
          placeholder="名称、内容或备注"
          @clear="search"
          @keyup.enter="search"
        />
        <el-select v-model="filters.channel" clearable placeholder="全部渠道" @change="search">
          <el-option v-for="c in channels" :key="c.code" :label="c.display_name" :value="c.code" />
        </el-select>
        <el-select v-model="filters.status" clearable placeholder="全部状态" @change="search">
          <el-option label="启用中" value="active" />
          <el-option label="已停用" value="disabled" />
        </el-select>
      </div>
      <div class="console-search-actions">
        <el-button type="primary" native-type="submit">查询</el-button>
        <el-button @click="resetFilters">重置</el-button>
      </div>
      <span class="console-search-note">{{ loading && !loaded ? '正在加载…' : `共 ${total} 个` }}</span>
    </form>

    <section class="console-table-panel">
      <div class="console-table-toolbar">
        <div class="console-table-toolbar__left">
          <span class="console-table-meta">二维码列表</span>
        </div>
        <div class="console-table-toolbar__right">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载…' : `当前显示 ${items.length} 个` }}</span>
        </div>
      </div>
      <el-table v-loading="loading" element-loading-text="正在加载二维码列表…" :data="items" row-key="id">
        <el-table-column label="图片" width="82" align="center">
          <template #default="{ row }">
            <el-image
              class="qr-thumb"
              :src="row.image_url"
              :alt="row.name"
              fit="contain"
              :preview-src-list="[row.image_url]"
              preview-teleported
              hide-on-click-modal
            />
          </template>
        </el-table-column>
        <el-table-column label="二维码名称 / 内容" min-width="230">
          <template #default="{ row }">
            <span class="qr-name">{{ row.name }}</span>
            <span v-if="row.content || row.decoded_text" class="console-cell-sub qr-content" :title="row.content || row.decoded_text">{{ row.content || row.decoded_text }}</span>
            <span v-else class="console-cell-sub">尚未识别，可编辑手动填写</span>
            <span v-if="row.ocr_text" class="console-cell-sub qr-ocr">文字识别：{{ row.ocr_text }}</span>
          </template>
        </el-table-column>
        <el-table-column label="所属应用" min-width="135">
          <template #default="{ row }">{{ row.app_name }}</template>
        </el-table-column>
        <el-table-column label="支付渠道" width="110">
          <template #default="{ row }">
            <el-tag size="small" effect="plain" :type="row.channel === 'alipay_qr' ? 'primary' : 'success'">{{ channelName(row.channel) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="金额规则" width="112">
          <template #default="{ row }">
            <span>{{ row.amount_mode === 'fixed' ? `固定 ${money(row.fixed_amount)}` : '不限金额' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'active' ? 'success' : 'info'">{{ row.status === 'active' ? '启用中' : '已停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="更新时间" width="160">
          <template #default="{ row }"><span class="console-muted">{{ dt(row.updated_at) }}</span></template>
        </el-table-column>
        <el-table-column v-if="canManage" label="操作" width="292" fixed="right" align="center" class-name="console-table-actions">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button link type="primary" :loading="busyId === row.id" @click="recognize(row)">重新识别</el-button>
            <el-button link type="primary" @click="toggle(row)">{{ row.status === 'active' ? '停用' : '启用' }}</el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="loading" class="console-empty console-empty--small"></div>
          <div v-else-if="loadFailed" class="console-empty">
            <strong>二维码列表加载失败</strong>
            <span>请检查网络或稍后重试。</span>
            <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
          </div>
          <div v-else class="console-empty">
            <strong>还没有二维码</strong>
            <span>当前范围“{{ scope.scopeLabel }}”内没有匹配的二维码。上传图片后会自动解析内容并尝试识别图片里的文字。</span>
          </div>
        </template>
      </el-table>
      <ConsolePagination v-if="loaded && !loadFailed" v-model:page="page" v-model:page-size="pageSize" :total="total" />
    </section>

    <el-dialog
      v-model="dialogOpen"
      :title="editingId ? '编辑二维码' : '新增二维码'"
      width="680px"
      class="console-dialog"
      :close-on-click-modal="false"
    >
      <form class="console-form-grid" @submit.prevent="save">
        <div class="console-form-item full">
          <label>二维码图片 {{ editingId ? '（不选择则保留原图）' : '*' }}</label>
          <div class="qr-upload-row">
            <div class="qr-upload-preview">
              <img v-if="previewUrl" :src="previewUrl" alt="待上传二维码" />
              <span v-else-if="editingId">当前图片</span>
              <span v-else>待上传</span>
            </div>
            <div class="qr-upload-control">
              <el-button size="small" @click="fileInput?.click()">{{ selectedFile ? '更换图片' : '选择图片' }}</el-button>
              <span class="console-muted">{{ selectedFile ? selectedFile.name : '支持常见图片格式，最大 2 兆' }}</span>
              <input ref="fileInput" type="file" accept="image/png,image/jpeg,image/webp" hidden @change="onFileChange" />
              <small class="console-muted">上传后会自动识别二维码内容，并尝试识别图片里的文字。</small>
            </div>
          </div>
        </div>
        <div class="console-form-item">
          <label>二维码名称 *</label>
          <el-input v-model="form.name" maxlength="100" placeholder="例如：门店微信收款码" />
        </div>
        <div class="console-form-item">
          <label>所属应用 *</label>
          <el-select v-model="form.app_owner" style="width: 100%" :disabled="!editingId && Boolean(scope.selectedPublicId)">
            <el-option value="" disabled label="请选择所属应用" />
            <el-option
              v-for="app in scope.apps"
              :key="app.public_id"
              :value="app.public_id"
              :label="app.name + (app.status === 'disabled' ? '（已停用）' : '')"
              :disabled="app.status === 'disabled' && (!editingId || app.public_id !== editingOwner)"
            />
          </el-select>
          <div class="console-hint">每张二维码只归属一个应用；修改归属会留下操作记录。</div>
        </div>
        <div class="console-form-item">
          <label>支付渠道</label>
          <el-select v-model="form.channel" style="width: 100%">
            <el-option v-for="c in channels" :key="c.code" :value="c.code" :label="c.display_name" />
          </el-select>
        </div>
        <div class="console-form-item">
          <label>金额类型</label>
          <el-select v-model="form.amount_mode" style="width: 100%">
            <el-option value="any" label="不限金额" />
            <el-option value="fixed" label="固定金额" />
          </el-select>
        </div>
        <div v-if="form.amount_mode === 'fixed'" class="console-form-item">
          <label>固定金额（元）</label>
          <el-input v-model="form.fixed_amount_yuan" inputmode="decimal" placeholder="0.00" />
        </div>
        <div class="console-form-item full">
          <label>二维码内容 / 支付链接</label>
          <el-input v-model="form.content" type="textarea" :rows="3" maxlength="4000" placeholder="留空时，上传后会自动填入解析出的二维码内容；也可以手动维护" />
          <div class="console-hint">内容仅用于展示和核对，不是付款到账的依据。</div>
        </div>
        <div class="console-form-item full">
          <label>备注</label>
          <el-input v-model="form.remark" maxlength="300" placeholder="例如：前台门店使用" />
        </div>
        <div class="full console-form-actions">
          <el-button @click="dialogOpen = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="saving">
            {{ saving ? '上传并识别中…' : (editingId ? '保存修改' : '保存并识别') }}
          </el-button>
        </div>
      </form>
    </el-dialog>
  </div>
</template>

<style scoped>
.qr-metrics--pending { min-height: 112px; }
.qr-thumb { width: 54px; height: 54px; padding: 3px; cursor: zoom-in; background: #fff; border: 1px solid var(--console-border); border-radius: 4px; }
.qr-thumb :deep(img) { width: 100%; height: 100%; object-fit: contain; }
.qr-name { font-weight: 600; }
.qr-content { max-width: 320px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.qr-ocr { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.qr-upload-row { display: flex; align-items: center; gap: 14px; padding: 12px; background: var(--console-panel-2); border: 1px dashed var(--console-border); border-radius: 4px; }
.qr-upload-preview { display: grid; width: 82px; height: 82px; flex: 0 0 auto; place-items: center; overflow: hidden; color: var(--console-text-3); font-size: 11px; background: #fff; border: 1px solid var(--console-border); border-radius: 4px; }
.qr-upload-preview img { width: 100%; height: 100%; object-fit: contain; }
.qr-upload-control { display: flex; min-width: 0; flex-direction: column; align-items: flex-start; gap: 6px; font-size: 12px; }
.qr-upload-control small { font-size: 11px; }
@media (max-width: 600px) {
  .qr-upload-row { align-items: flex-start; flex-direction: column; }
  .qr-content { max-width: 200px; }
}
</style>
