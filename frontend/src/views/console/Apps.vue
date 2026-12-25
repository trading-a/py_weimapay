<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import ConsolePagination from '../../components/ConsolePagination.vue'
import { useClientPagination } from '../../composables/useClientPagination'
import { useAuthStore } from '../../stores/auth'
import { useAppScopeStore } from '../../stores/appScope'
import { channelName, dt } from '../../utils/format'

const auth = useAuthStore()
const appScope = useAppScopeStore()
const router = useRouter()
const allItems = ref<any[]>([])
const globalChannels = ref<any[]>([])
const loading = ref(true)
const loaded = ref(false)
const loadFailed = ref(false)
const dialogOpen = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const secretsOpen = ref(false)
const secrets = ref<any>({})
const monitorOpen = ref(false)
const monitorLoading = ref(false)
const monitorError = ref('')
const monitor = ref<any>(null)
const monitorApp = ref<any>(null)
const credentialsOpen = ref(false)
const credentialsLoading = ref(false)
const credentialsError = ref('')
const credentialsRotating = ref('')
const credentials = ref<any>(null)
const credentialsApp = ref<any>(null)
const canManage = computed(() => auth.can('merchant:apps:manage'))
const allowAppCreation = computed(() => auth.me?.features?.allow_app_creation !== false)
const { page, pageSize, total, items, resetPage } = useClientPagination(allItems)
let requestSeq = 0
const defaults = () => ({
  name: '', mid: '', key: '', default_notify_url: '', default_return_url: '',
  allowed_domains: '', allowed_query_ips: '', allowed_channels: [] as string[], fee_percent: 0.38,
  timeout_minutes: 5, status: 'active',
})
const form = reactive(defaults())

async function load() {
  const seq = ++requestSeq
  loading.value = true
  loadFailed.value = false
  try {
    const [apps, channels] = await Promise.all([http.get('/console/apps'), http.get('/console/channels')]) as any[]
    if (seq !== requestSeq) return
    allItems.value = apps.items || []
    globalChannels.value = (channels.items || []).filter((c: any) => c.enabled)
    loaded.value = true
  } catch (e) {
    if (seq !== requestSeq) return
    if (!loaded.value) loadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function openExternal(path: string) {
  window.open(path, '_blank', 'noopener')
}

function openCreate() {
  if (!allowAppCreation.value) {
    ElMessage.warning('平台暂未开放创建新应用')
    return
  }
  Object.assign(form, defaults())
  form.allowed_channels = globalChannels.value.map((c) => c.code)
  editingId.value = null
  dialogOpen.value = true
}

function openEdit(app: any) {
  Object.assign(form, {
    name: app.name, mid: app.mid || '', key: '',
    default_notify_url: app.default_notify_url || '', default_return_url: app.default_return_url || '',
    allowed_domains: (app.allowed_domains || []).join('\n'), allowed_query_ips: (app.allowed_query_ips || []).join('\n'),
    allowed_channels: [...(app.allowed_channels || [])], fee_percent: app.fee_bps / 100, timeout_minutes: app.timeout_minutes, status: app.status,
  })
  editingId.value = app.id
  dialogOpen.value = true
}

async function save() {
  if (!editingId.value && !allowAppCreation.value) {
    dialogOpen.value = false
    ElMessage.warning('平台暂未开放创建新应用')
    return
  }
  if (!form.name.trim()) { ElMessage.warning('请填写应用名称'); return }
  if (!/^\d+(\.\d{1,2})?$/.test(String(form.fee_percent)) || Number(form.fee_percent) < 0 || Number(form.fee_percent) > 50) {
    ElMessage.warning('收款费率需在 0% 到 50% 之间，最多保留两位小数'); return
  }
  const feeBps = Math.round(Number(form.fee_percent) * 100)
  saving.value = true
  try {
    const payload: any = {
      name: form.name, mid: form.mid, default_notify_url: form.default_notify_url,
      default_return_url: form.default_return_url, allowed_domains: form.allowed_domains,
      allowed_query_ips: form.allowed_query_ips, allowed_channels: form.allowed_channels,
      fee_bps: feeBps, timeout_minutes: Number(form.timeout_minutes), status: form.status,
    }
    if (form.key) payload.key = form.key
    let res: any
    if (editingId.value) res = await http.patch(`/console/apps/${editingId.value}`, payload)
    else res = await http.post('/console/apps', payload)
    const wasCreating = !editingId.value
    dialogOpen.value = false
    secrets.value = { ...(res.secrets || {}), mid: res.app.mid, isNew: wasCreating }
    if (secrets.value.key) { secretsOpen.value = true; await auth.fetchMe() }
    ElMessage.success(wasCreating ? '应用创建成功' : '应用配置已保存')
    if (wasCreating) resetPage()
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    saving.value = false
  }
}

async function openCredentials(app: any) {
  credentialsApp.value = app
  credentialsOpen.value = true
  credentialsLoading.value = true
  credentialsError.value = ''
  credentials.value = null
  try {
    credentials.value = await http.get(`/console/apps/${app.id}/credentials`)
  } catch (e) {
    credentialsError.value = (e as Error).message
  } finally {
    credentialsLoading.value = false
  }
}

function clearCredentials() {
  credentials.value = null
  credentialsError.value = ''
  credentialsRotating.value = ''
}

function openMonitorFromCredentials() {
  const app = credentialsApp.value
  credentialsOpen.value = false
  if (app) window.setTimeout(() => openMonitorConfig(app), 0)
}

async function loadCredentials() {
  if (!credentialsApp.value) return
  credentialsLoading.value = true
  credentialsError.value = ''
  try {
    credentials.value = await http.get(`/console/apps/${credentialsApp.value.id}/credentials`)
  } catch (e) {
    credentialsError.value = (e as Error).message
  } finally {
    credentialsLoading.value = false
  }
}

async function rotateSecret() {
  if (!credentialsApp.value) return
  try {
    await ElMessageBox.confirm(
      '轮换后接口签名和当前监控端配置中的旧密钥立即失效。你的技术开发和监控端都需要改用新密钥。确认继续？',
      '轮换通信密钥',
      { type: 'warning', confirmButtonText: '确认轮换', cancelButtonText: '取消', customClass: 'console-message-box' },
    )
    credentialsRotating.value = 'key'
    const res = await http.post(`/console/apps/${credentialsApp.value.id}/rotate-secret`) as any
    credentialsApp.value = res.app
    credentials.value = { ...credentials.value, app: res.app, key: res.key, mid: res.app.mid }
    ElMessage.success('通信密钥已轮换，请重新获取监控端配置')
    await load()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error((e as Error).message)
  } finally {
    credentialsRotating.value = ''
  }
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.warning('浏览器未允许自动复制，请手动选择')
  }
}

async function openMonitorConfig(app: any) {
  if (!app.key_set) {
    ElMessage.warning('请先为应用配置通信密钥')
    return
  }
  monitorApp.value = app
  monitorOpen.value = true
  monitorLoading.value = true
  monitorError.value = ''
  monitor.value = null
  try {
    monitor.value = await http.get(`/console/apps/${app.id}/monitor-config`)
  } catch (e) {
    monitorError.value = (e as Error).message
  } finally {
    monitorLoading.value = false
  }
}

function retryMonitor() {
  if (monitorApp.value) void openMonitorConfig(monitorApp.value)
}

function clearMonitorConfig() {
  monitor.value = null
  monitorError.value = ''
}

function channelsOf(app: any): string {
  const codes = app.allowed_channels?.length ? app.allowed_channels : app.available_channels.filter((c: any) => c.enabled).map((c: any) => c.code)
  return codes.map(channelName).join(' / ') || '未配置'
}

async function viewBusiness(app: any) {
  await appScope.ensureLoaded()
  appScope.select(app.public_id)
  await router.push('/console/payments')
}

onMounted(() => { void load() })
</script>

<template>
  <div class="console-page">
    <ConsolePageHeader
      title="应用管理"
      description="一个应用对应一个网站、小程序或业务场景，分别管理收款渠道、接入密钥和到账通知地址。审核通过且尚无应用时，系统会自动创建一个默认收款应用。"
    >
      <template #actions>
        <el-button @click="openExternal('/docs/api')">接口文档</el-button>
        <el-button v-if="canManage" type="primary" @click="openCreate">＋ 新增应用</el-button>
      </template>
    </ConsolePageHeader>

    <el-alert
      v-if="!allowAppCreation"
      class="console-alert"
      type="warning"
      :closable="false"
      show-icon
      title="平台暂未开放创建新应用；已有应用仍可正常查看、编辑配置和轮换密钥。"
    />

    <el-alert class="console-alert" type="info" :closable="false" show-icon>
      <template #title>
        <strong>接入说明：</strong>请查看 <a href="/docs/api" target="_blank" rel="noopener">接口文档</a>，监控端文件在 <a href="/downloads" target="_blank" rel="noopener">工具下载</a>中。应用密钥可在具备管理权限时通过“密钥管理”随时查看和轮换，每次操作都会留下记录。
      </template>
    </el-alert>

    <section class="console-table-panel">
      <div class="console-table-toolbar">
        <div class="console-table-toolbar__left">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载应用列表…' : `${auth.merchant?.name} 的应用，共 ${total} 个` }}</span>
        </div>
        <div class="console-table-toolbar__right">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载…' : `当前显示 ${items.length} 个` }}</span>
        </div>
      </div>
      <el-table v-loading="loading" element-loading-text="正在加载应用列表…" :data="items" row-key="id">
        <el-table-column label="应用" min-width="175">
          <template #default="{ row }">
            <span style="font-weight: 600">{{ row.name }}</span>
            <span class="console-cell-sub console-mono">{{ row.public_id }}</span>
          </template>
        </el-table-column>
        <el-table-column label="接入号" min-width="150">
          <template #default="{ row }">
            <span class="console-mono" style="font-weight: 600">{{ row.mid || '未设置' }}</span>
            <span class="console-cell-sub">{{ row.key_set ? '通信密钥已配置' : '未配置密钥' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="可用渠道" min-width="170">
          <template #default="{ row }">
            <span>{{ channelsOf(row) }}</span>
            <span class="console-cell-sub">{{ row.default_notify_url ? '已登记默认通知' : '未登记通知地址' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="费率 / 超时" width="126">
          <template #default="{ row }">
            <span class="console-number">{{ (row.fee_bps / 100).toFixed(2) }}%</span>
            <span class="console-cell-sub">{{ row.timeout_minutes }} 分钟超时</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="88">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'active' ? 'success' : 'info'">{{ row.status === 'active' ? '已启用' : '已停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="更新时间" width="162">
          <template #default="{ row }"><span class="console-muted">{{ dt(row.updated_at) }}</span></template>
        </el-table-column>
        <el-table-column label="操作" width="300" fixed="right" align="center" class-name="console-table-actions">
          <template #default="{ row }">
            <el-button v-if="auth.can('merchant:payments:read')" link type="primary" @click="viewBusiness(row)">查看业务</el-button>
            <el-button v-if="canManage" link type="primary" @click="openEdit(row)">配置</el-button>
            <el-button v-if="canManage" link type="primary" @click="openCredentials(row)">密钥管理</el-button>
            <el-button
              v-if="canManage"
              link
              type="primary"
              :disabled="!row.key_set"
              :title="row.key_set ? '查看监控端二维码和配置字符串' : '请先配置通信密钥'"
              @click="openMonitorConfig(row)"
            >监控端配置</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="loading" class="console-empty console-empty--small"></div>
          <div v-else-if="loadFailed" class="console-empty">
            <strong>应用列表加载失败</strong>
            <span>应用或渠道信息读取失败，请检查网络或稍后重试。</span>
            <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
          </div>
          <div v-else class="console-empty">
            <strong>还没有应用</strong>
            <span>创建一个应用后，它会拥有独立的应用编号和接入信息。</span>
          </div>
        </template>
      </el-table>
      <ConsolePagination v-if="loaded && !loadFailed" v-model:page="page" v-model:page-size="pageSize" :total="total" />
    </section>

    <el-dialog
      v-model="dialogOpen"
      :title="editingId ? '配置应用' : '新增应用'"
      width="700px"
      class="console-dialog"
      :close-on-click-modal="false"
    >
      <form class="console-form-grid" @submit.prevent="save">
        <div class="console-form-item">
          <label>应用名称 *</label>
          <el-input v-model="form.name" maxlength="100" placeholder="例如：主站收款" />
        </div>
        <div class="console-form-item">
          <label>应用状态</label>
          <el-select v-model="form.status" style="width: 100%">
            <el-option value="active" label="启用" />
            <el-option value="disabled" label="停用（阻止新支付）" />
          </el-select>
        </div>
        <div class="console-form-section">收款设置</div>
        <div class="console-form-item full">
          <label>允许使用的渠道</label>
          <el-checkbox-group v-model="form.allowed_channels" class="apps-channel-checks">
            <el-checkbox v-for="c in globalChannels" :key="c.code" :value="c.code">
               {{ c.display_name }}<span v-if="c.test_provider" class="console-muted">（测试）</span><span v-else-if="c.provider === 'personal_qr'" class="console-muted">（个人收款码）</span>
            </el-checkbox>
          </el-checkbox-group>
          <span v-if="!globalChannels.length" class="console-muted">当前没有已启用的渠道，请先联系平台开通。</span>
        </div>
        <div class="console-form-item">
          <label>收款费率（%）</label>
          <el-input v-model.number="form.fee_percent" type="number" min="0" max="50" step="0.01" />
          <div class="console-hint">按成功收款金额计算，例如填写 0.60 表示 0.60%。</div>
        </div>
        <div class="console-form-item">
          <label>支付有效期（分钟）</label>
          <el-input v-model.number="form.timeout_minutes" type="number" min="1" max="1440" />
          <div class="console-hint">用于接口返回的支付有效期和订单过期判断。</div>
        </div>
        <div class="console-form-section">技术接入</div>
        <div class="console-form-item">
          <label>接入号</label>
          <el-input v-model="form.mid" placeholder="留空自动生成" />
          <div class="console-hint">可直接填写已有系统的接入号。</div>
        </div>
        <div class="console-form-item">
          <label>通信密钥 {{ editingId ? '（留空不修改）' : '' }}</label>
          <el-input v-model="form.key" autocomplete="off" placeholder="留空自动生成" />
          <div class="console-hint">仅用于接口签名与通知，请只通过可信渠道填写。</div>
        </div>
        <div class="console-form-item">
          <label>默认通知地址</label>
          <el-input v-model="form.default_notify_url" placeholder="请输入默认通知地址" />
        </div>
        <div class="console-form-item">
          <label>默认返回地址</label>
          <el-input v-model="form.default_return_url" placeholder="请输入默认返回地址" />
        </div>
        <div class="console-form-item">
          <label>允许的通知 / 返回域名</label>
          <el-input v-model="form.allowed_domains" type="textarea" :rows="3" placeholder="每行填写一个域名" />
          <div class="console-hint">不填域名时可由上面的默认地址自动补入；订单临时传入的地址也必须匹配这些域名。</div>
        </div>
        <div class="console-form-item">
          <label>查询接口的来源地址</label>
          <el-input v-model="form.allowed_query_ips" type="textarea" :rows="3" placeholder="每行填写一个来源地址，生产环境建议填写商户服务器出口地址" />
          <div class="console-hint">查询接口没有签名，建议填写商户服务器的出口地址作为来源白名单。</div>
        </div>
        <el-alert class="console-alert full" type="info" :closable="false" show-icon title="保存后，新配置对之后创建的订单生效；已经创建的支付单保留原金额和费率。" />
        <div class="full console-form-actions">
          <el-button @click="dialogOpen = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="saving">
            {{ saving ? '正在保存…' : (editingId ? '保存' : '创建应用') }}
          </el-button>
        </div>
      </form>
    </el-dialog>

    <el-dialog v-model="secretsOpen" title="应用接入信息" width="560px" class="console-dialog" :close-on-click-modal="false">
      <el-alert
        class="console-alert"
        type="info"
        :closable="false"
        show-icon
        title="以下接入信息已生效，可随时在“密钥管理”中再次查看和轮换。请只保存在安全位置，不要写入公开代码或日志。"
        style="margin-bottom: 16px"
      />
      <div v-if="secrets.mid" class="apps-secret-row">
        <span>接入号</span><b class="console-mono">{{ secrets.mid }}</b>
      </div>
      <div v-if="secrets.key" class="apps-secret-row">
        <span>通信密钥</span><b class="console-mono">{{ secrets.key }}</b>
      </div>
      <div v-if="secrets.key" class="apps-secret-box">请求签名：对接入号、支付单号、业务参数、类型、金额和通信密钥依次拼接后计算摘要，具体规则见接口文档。</div>
      <template #footer>
        <el-button type="primary" @click="secretsOpen = false">我知道了</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="credentialsOpen" title="密钥管理" width="660px" class="console-dialog" destroy-on-close @closed="clearCredentials">
      <div v-loading="credentialsLoading" element-loading-text="正在读取接入信息…" class="apps-dialog-loading">
        <template v-if="!credentialsLoading && credentialsError">
          <el-alert type="warning" :closable="false" show-icon :title="credentialsError" />
          <div style="margin-top: 12px">
            <el-button size="small" @click="loadCredentials">重新读取</el-button>
          </div>
        </template>
        <div v-else-if="!credentialsLoading && credentials" class="apps-credentials-panel">
          <el-alert class="console-alert" type="info" :closable="false" show-icon title="应用配置可在“配置”中查看和修改；这里展示当前生效的接入信息。查看和轮换都需要应用管理权限，每次操作都会留下记录。" />
          <section class="apps-credentials-block">
            <div class="apps-credentials-block-head">
              <div><b>接口接入</b><small>请求签名、回调与监控端配置</small></div>
              <el-button :loading="credentialsRotating === 'key'" @click="rotateSecret">轮换通信密钥</el-button>
            </div>
            <div class="apps-secret-row">
              <span>接入号</span><b class="console-mono apps-secret-value">{{ credentials.mid || '未配置' }}</b>
              <el-button link type="primary" :disabled="!credentials.mid" @click="copy(credentials.mid)">复制</el-button>
            </div>
            <div class="apps-secret-row">
              <span>通信密钥</span><b class="console-mono apps-secret-value">{{ credentials.key || '未配置' }}</b>
              <el-button link type="primary" :disabled="!credentials.key" @click="copy(credentials.key)">复制</el-button>
            </div>
          </section>
          <el-alert class="console-alert" type="warning" :closable="false" show-icon title="轮换立即生效。轮换通信密钥后，接口签名和当前监控端二维码、配置字符串都会失效，请先安排好技术开发同步更新。" />
          <div class="apps-dialog-footer">
            <el-button @click="openExternal('/downloads')">打开工具下载</el-button>
            <el-button type="primary" @click="openMonitorFromCredentials">打开监控端配置</el-button>
          </div>
        </div>
      </div>
    </el-dialog>

    <el-dialog v-model="monitorOpen" title="监控端配置" width="700px" class="console-dialog" destroy-on-close @closed="clearMonitorConfig">
      <div v-loading="monitorLoading" element-loading-text="正在生成监控端配置…" class="apps-dialog-loading">
        <template v-if="!monitorLoading && monitorError">
          <el-alert type="warning" :closable="false" show-icon :title="monitorError" />
          <div style="margin-top: 12px"><el-button size="small" @click="retryMonitor">重新读取</el-button></div>
        </template>
        <div v-else-if="!monitorLoading && monitor" class="apps-monitor-config">
          <el-alert class="console-alert" type="info" :closable="false" show-icon title="请使用监控端安装包扫描右侧二维码，或在监控端内手工粘贴下方配置字符串。两种方式写入的是同一份配置。" />
          <div class="apps-monitor-grid">
            <figure class="apps-monitor-qr">
              <img :src="monitor.qr_data_url" :alt="`${monitor.app_name} 的监控端配置二维码`" />
              <figcaption>{{ monitor.app_name }} · 监控端二维码</figcaption>
            </figure>
            <div class="apps-monitor-copy">
              <span class="apps-monitor-label">服务地址（监控端中称“网关主机”）</span>
              <b class="console-mono">{{ monitor.gateway_host }}</b>
              <span class="apps-monitor-label" style="margin-top: 14px">配置字符串</span>
              <code class="apps-config-string">{{ monitor.config_string }}</code>
              <el-button type="primary" @click="copy(monitor.config_string)">复制配置字符串</el-button>
              <ol class="apps-monitor-steps">
                <li>在挂机手机安装并打开监控端，允许通知使用权。</li>
                <li>扫码，或用“手工配置”粘贴上面的完整字符串。</li>
                <li>保持手机联网、系统时间准确，并给监控端后台运行权限。</li>
              </ol>
            </div>
          </div>
          <el-alert class="console-alert" type="warning" :closable="false" show-icon title="二维码和配置字符串包含通信密钥，只应交给本商户的挂机手机。不要截图转发到群聊或公开页面。" />
          <div class="apps-dialog-footer">
            <el-button @click="openExternal('/downloads')">打开工具下载</el-button>
            <el-button @click="monitorOpen = false; router.push('/console/app-push')">查看到账监控</el-button>
          </div>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
.apps-channel-checks { display: flex; flex-wrap: wrap; gap: 8px 18px; }
.apps-secret-row { display: flex; align-items: center; gap: 12px; padding: 11px 0; border-bottom: 1px solid var(--console-border); }
.apps-secret-row > span { flex: 0 0 auto; color: var(--console-text-3); font-size: 12px; }
.apps-secret-row > b { min-width: 0; flex: 1; text-align: right; overflow-wrap: anywhere; font-size: 12px; }
.apps-secret-box { margin-top: 14px; padding: 12px 14px; color: var(--console-text-2); font-size: 12px; line-height: 1.75; background: var(--console-panel-2); border: 1px solid var(--console-border); border-radius: 4px; }
.apps-dialog-loading { min-height: 180px; }
.apps-credentials-panel { display: flex; flex-direction: column; gap: 14px; }
.apps-credentials-block { padding: 0 14px; background: var(--console-panel-2); border: 1px solid var(--console-border); border-radius: 4px; }
.apps-credentials-block-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 0 10px; border-bottom: 1px solid var(--console-border); }
.apps-credentials-block-head b { display: block; font-size: 13px; }
.apps-credentials-block-head small { display: block; margin-top: 2px; color: var(--console-text-3); font-size: 11px; }
.apps-secret-value { word-break: break-all; }
.apps-dialog-footer { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.apps-monitor-config { display: flex; flex-direction: column; gap: 14px; }
.apps-monitor-grid { display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: 20px; align-items: start; }
.apps-monitor-qr { margin: 0; padding: 12px; text-align: center; background: var(--console-panel-2); border: 1px solid var(--console-border); border-radius: 4px; }
.apps-monitor-qr img { display: block; width: 100%; max-width: 170px; aspect-ratio: 1; margin: 0 auto; background: #fff; border-radius: 4px; image-rendering: pixelated; }
.apps-monitor-qr figcaption { margin-top: 8px; color: var(--console-text-3); font-size: 11px; line-height: 1.6; }
.apps-monitor-copy { display: flex; min-width: 0; flex-direction: column; align-items: flex-start; gap: 8px; }
.apps-monitor-label { color: var(--console-text-3); font-size: 11px; font-weight: 600; }
.apps-config-string { display: block; width: 100%; padding: 10px 12px; color: var(--console-text-1); font-family: Consolas, "SFMono-Regular", monospace; font-size: 11px; line-height: 1.7; word-break: break-all; background: var(--console-panel-2); border: 1px solid var(--console-border); border-radius: 4px; user-select: all; }
.apps-monitor-steps { margin: 2px 0 0; padding-left: 18px; color: var(--console-text-3); font-size: 12px; line-height: 1.85; }
@media (max-width: 650px) {
  .apps-monitor-grid { grid-template-columns: 1fr; }
  .apps-monitor-qr img { max-width: 220px; }
  .apps-credentials-block-head { align-items: flex-start; flex-direction: column; }
  .apps-secret-row { flex-wrap: wrap; }
  .apps-secret-row > b { text-align: left; }
}
</style>
