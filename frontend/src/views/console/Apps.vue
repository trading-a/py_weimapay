<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../../api/http'
import { useAuthStore } from '../../stores/auth'
import { channelName, dt } from '../../utils/format'

const auth = useAuthStore()
const items = ref<any[]>([])
const globalChannels = ref<any[]>([])
const loading = ref(false)
const dialogOpen = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const secretsOpen = ref(false)
const secrets = ref<any>({})
const monitorOpen = ref(false)
const monitorLoading = ref(false)
const monitorError = ref('')
const monitor = ref<any>(null)
const canManage = computed(() => auth.can('merchant:apps:manage'))
const defaults = () => ({
  name: '', legacy_mid: '', legacy_key: '', default_notify_url: '', default_return_url: '',
  allowed_domains: '', allowed_query_ips: '', allowed_channels: [] as string[], fee_bps: 38,
  legacy_timeout_minutes: 5, status: 'active',
})
const form = reactive(defaults())

async function load() {
  loading.value = true
  try {
    const [apps, channels] = await Promise.all([http.get('/console/apps'), http.get('/console/channels')]) as any[]
    items.value = apps.items
    globalChannels.value = channels.items.filter((c: any) => c.enabled)
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function openCreate() {
  Object.assign(form, defaults())
  form.allowed_channels = globalChannels.value.map((c) => c.code)
  editingId.value = null
  dialogOpen.value = true
}
function openEdit(app: any) {
  Object.assign(form, {
    name: app.name, legacy_mid: app.legacy_mid || '', legacy_key: '',
    default_notify_url: app.default_notify_url || '', default_return_url: app.default_return_url || '',
    allowed_domains: (app.allowed_domains || []).join('\n'), allowed_query_ips: (app.allowed_query_ips || []).join('\n'),
    allowed_channels: [...(app.allowed_channels || [])], fee_bps: app.fee_bps, legacy_timeout_minutes: app.legacy_timeout_minutes, status: app.status,
  })
  editingId.value = app.id
  dialogOpen.value = true
}
async function save() {
  if (!form.name.trim()) { ElMessage.warning('请填写应用名称'); return }
  saving.value = true
  try {
    const payload: any = {
      name: form.name, legacy_mid: form.legacy_mid, default_notify_url: form.default_notify_url,
      default_return_url: form.default_return_url, allowed_domains: form.allowed_domains,
      allowed_query_ips: form.allowed_query_ips, allowed_channels: form.allowed_channels,
      fee_bps: Number(form.fee_bps), legacy_timeout_minutes: Number(form.legacy_timeout_minutes), status: form.status,
    }
    if (form.legacy_key) payload.legacy_key = form.legacy_key
    let res: any
    if (editingId.value) res = await http.patch(`/console/apps/${editingId.value}`, payload)
    else res = await http.post('/console/apps', payload)
    dialogOpen.value = false
    secrets.value = { ...(res.secrets || {}), legacy_mid: res.app.legacy_mid, v2_key_id: res.app.v2_key_id, isNew: !editingId.value }
    if (secrets.value.legacy_key || secrets.value.v2_secret) { secretsOpen.value = true; await auth.fetchMe() }
    ElMessage.success(editingId.value ? '应用配置已保存并发布' : '应用创建成功')
    await load()
  } catch (e) { ElMessage.error((e as Error).message) } finally { saving.value = false }
}
async function rotateSecret(app: any) {
  try {
    await ElMessageBox.confirm('轮换后旧的新接口密钥立即失效。旧版接入密钥不会变化。确认继续？', '轮换新接口密钥', { type: 'warning', confirmButtonText: '确认轮换', cancelButtonText: '取消' })
    const res = await http.post(`/console/apps/${app.id}/rotate-v2-secret`) as any
    secrets.value = { v2_secret: res.secret, v2_key_id: res.key_id, legacy_mid: res.app.legacy_mid }
    secretsOpen.value = true
    await load()
  } catch (e) { if (e !== 'cancel' && e !== 'close') ElMessage.error((e as Error).message) }
}
async function copy(text: string) {
  try { await navigator.clipboard.writeText(text); ElMessage.success('已复制') } catch { ElMessage.warning('浏览器未允许自动复制，请手动选择') }
}
async function openMonitorConfig(app: any) {
  if (!app.legacy_key_set) {
    ElMessage.warning('请先为应用配置旧版通信密钥')
    return
  }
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
function clearMonitorConfig() {
  monitor.value = null
  monitorError.value = ''
}
function channelsOf(app: any): string {
  const codes = app.allowed_channels?.length ? app.allowed_channels : app.available_channels.filter((c: any) => c.enabled).map((c: any) => c.code)
  return codes.map(channelName).join(' / ') || '未配置'
}
onMounted(load)
</script>

<template>
  <div>
    <div class="page-head">
      <div><span class="eyebrow">Applications & credentials</span><h1>应用管理</h1><p>应用是一个商户下的独立接入身份，拥有自己的旧版接入号、接口密钥、回调域名和允许使用的渠道。保存后会立即发布给网关。</p></div>
      <div class="actions apps-actions">
        <a href="/docs/legacy-api" target="_blank" rel="noopener" class="btn btn-ghost btn-sm">旧版接口文档 ↗</a>
        <a href="/docs/api-v1" target="_blank" rel="noopener" class="btn btn-ghost btn-sm">V1 接口文档 ↗</a>
        <button v-if="canManage" class="btn btn-primary btn-sm" @click="openCreate">＋ 新增应用</button>
      </div>
    </div>
    <div class="callout info" style="margin-bottom:16px"><span>i</span><div><strong>接入文档：</strong>接入号、密钥、回调和监控端的配置方式见 <a href="/docs/legacy-api" target="_blank" rel="noopener">旧版接口文档</a>，新接入也可查看 <a href="/docs/api-v1" target="_blank" rel="noopener">V1 接口文档</a>。监控端文件在 <a href="/downloads" target="_blank" rel="noopener">下载中心</a>；旧版通信密钥可在具备管理权限时通过“监控端配置”查看并记录审计。</div></div>
    <section class="panel">
      <div class="panel-head"><div><h3>{{ auth.merchant?.name }} 的应用</h3><p>{{ items.length }} 个接入身份</p></div></div>
      <div class="data-table-wrap"><table class="data-table" v-loading="loading">
        <thead><tr><th>应用</th><th>旧版接入号</th><th>可用渠道</th><th>费率 / 超时</th><th>状态</th><th>更新时间</th><th></th></tr></thead>
        <tbody>
          <tr v-for="app in items" :key="app.id">
            <td><b>{{ app.name }}</b><span class="cell-sub">{{ app.public_id }}</span></td>
            <td><b class="mono" style="font-size:12px">{{ app.legacy_mid || '未设置' }}</b><span class="cell-sub">{{ app.legacy_key_set ? '通信密钥已配置' : '未配置密钥' }}</span></td>
            <td>{{ channelsOf(app) }}<span class="cell-sub">{{ app.default_notify_url ? '已登记默认回调' : '未登记回调地址' }}</span></td>
            <td>{{ (app.fee_bps / 100).toFixed(2) }}%<span class="cell-sub">{{ app.legacy_timeout_minutes }} 分钟超时</span></td>
            <td><span class="tag" :class="app.status === 'active' ? 'ok' : 'neutral'">{{ app.status === 'active' ? '已启用' : '已停用' }}</span></td>
            <td class="muted">{{ dt(app.updated_at) }}</td>
            <td class="app-actions">
              <button v-if="canManage" class="btn btn-ghost btn-sm" @click="openEdit(app)">配置</button>
              <button v-if="canManage" class="btn btn-ghost btn-sm" :disabled="!app.legacy_key_set" :title="app.legacy_key_set ? '查看监控端二维码和配置字符串' : '请先配置旧版通信密钥'" @click="openMonitorConfig(app)">监控端配置</button>
              <button v-if="canManage" class="btn btn-quiet btn-sm" @click="rotateSecret(app)">轮换 V1 密钥</button>
            </td>
          </tr>
          <tr v-if="!loading && !items.length"><td colspan="7"><div class="empty"><strong>还没有接入应用</strong>创建一个应用后，它会拥有独立的应用编号和接入凭据。</div></td></tr>
        </tbody>
      </table></div>
    </section>

    <el-dialog v-model="dialogOpen" :title="editingId ? '配置应用' : '新增应用'" width="680px" :close-on-click-modal="false">
      <form class="form-grid" @submit.prevent="save">
        <div class="field"><label>应用名称 *</label><input v-model="form.name" class="field-input" maxlength="100" placeholder="例如：主站收款" /></div>
        <div class="field"><label>应用状态</label><select v-model="form.status" class="field-select"><option value="active">启用</option><option value="disabled">停用（阻止新支付）</option></select></div>
        <div class="field"><label>旧版接入号 mid</label><input v-model="form.legacy_mid" class="field-input" placeholder="留空自动生成" /><div class="hint">现有商户可直接填写原平台的 mid，不需要商户修改代码。</div></div>
        <div class="field"><label>旧版通信密钥 {{ editingId ? '（留空不修改）' : '' }}</label><input v-model="form.legacy_key" class="field-input" autocomplete="off" placeholder="留空自动生成" /><div class="hint">用于旧版 MD5 签名与回调。请只通过可信渠道填写。</div></div>
        <div class="field"><label>默认异步通知地址 notifyUrl</label><input v-model="form.default_notify_url" class="field-input" placeholder="https://merchant.example.com/pay/notify" /></div>
        <div class="field"><label>默认返回地址 returnUrl</label><input v-model="form.default_return_url" class="field-input" placeholder="https://merchant.example.com/pay/result" /></div>
        <div class="field"><label>允许的回调域名</label><textarea v-model="form.allowed_domains" class="field-input" placeholder="每行一个域名，例如 merchant.example.com"></textarea><div class="hint">不填域名时可由上面的默认地址自动补入；订单临时传入的地址也必须匹配这些域名。</div></div>
        <div class="field"><label>旧查询接口允许的来源 IP</label><textarea v-model="form.allowed_query_ips" class="field-input" placeholder="每行一个 IP 地址。生产建议填写商户服务器出口 IP"></textarea><div class="hint">旧版 getOrder/checkOrder 无签名，用来源白名单降低订单号被枚举的风险。</div></div>
        <div class="field full"><label>允许使用的渠道</label><div class="checkbox-row"><label v-for="c in globalChannels" :key="c.code" class="check-pill"><input v-model="form.allowed_channels" type="checkbox" :value="c.code" />{{ c.display_name }} <span class="muted">{{ c.test_provider ? '测试' : '' }}</span></label><span v-if="!globalChannels.length" class="muted">当前没有已启用的渠道，请先由平台管理员启用。</span></div></div>
        <div class="field"><label>平台费率（基点）</label><input v-model.number="form.fee_bps" class="field-input" type="number" min="0" max="5000" /><div class="hint">100 基点 = 1%。费用按每笔成功支付时的费率快照计算。</div></div>
        <div class="field"><label>旧版支付有效期（分钟）</label><input v-model.number="form.legacy_timeout_minutes" class="field-input" type="number" min="1" max="1440" /><div class="hint">返回给旧接口的 timeOut，用于旧订单过期与展示。</div></div>
        <div class="callout info full"><span>i</span><div>保存后，新配置立刻影响之后创建的支付单；已经创建的支付单保留原金额和费率。旧版密钥不要与新的安全接口密钥混用。</div></div>
        <div class="full form-actions"><button type="button" class="btn btn-ghost" @click="dialogOpen=false">取消</button><button class="btn btn-primary" :disabled="saving">{{ saving ? '正在发布…' : (editingId ? '保存并发布' : '创建应用') }}</button></div>
      </form>
    </el-dialog>

    <el-dialog v-model="secretsOpen" title="请立即保存接入凭据" width="560px" :close-on-click-modal="false">
      <div class="callout warn" style="margin-bottom:16px"><span>!</span><div>新接口密钥只在本次显示，关闭后平台不会再次明文展示。旧版通信密钥可由具备应用管理权限的成员通过“监控端配置”再次查看，并会记录审计。请只保存在商户的安全配置中，不要写入前端代码或日志。</div></div>
      <div class="secret-row" v-if="secrets.legacy_mid"><span class="key">旧版接入号 mid</span><b class="mono">{{ secrets.legacy_mid }}</b></div>
      <div v-if="secrets.legacy_key" class="secret-row"><span class="key">旧版通信密钥</span><b class="mono">{{ secrets.legacy_key }}</b></div>
      <div v-if="secrets.v2_key_id" class="secret-row"><span class="key">新接口 Key ID</span><b class="mono">{{ secrets.v2_key_id }}</b></div>
      <div v-if="secrets.v2_secret" class="secret-row"><span class="key">新接口密钥</span><b class="mono">{{ secrets.v2_secret }}</b></div>
      <div class="secret-box" v-if="secrets.legacy_key">旧版请求签名：md5(mid + payId + param + type + price + legacy_key)</div>
      <template #footer><button class="btn btn-primary" @click="secretsOpen=false">我已保存</button></template>
    </el-dialog>

    <el-dialog v-model="monitorOpen" title="监控端配置" width="680px" destroy-on-close @closed="clearMonitorConfig">
      <div v-if="monitorLoading" class="monitor-state">正在生成监控端配置…</div>
      <div v-else-if="monitorError" class="callout warn"><span>!</span><div>{{ monitorError }}</div></div>
      <div v-else-if="monitor" class="monitor-config">
        <div class="callout info"><span>i</span><div>用 <b>budpay.apk</b> 扫描右侧二维码，或在 APK 内手工粘贴下方配置字符串。两种方式写入的是同一份配置。</div></div>
        <div class="monitor-grid">
          <figure class="monitor-qr">
            <img :src="monitor.qr_data_url" :alt="`${monitor.app_name} 的监控端配置二维码`" />
            <figcaption>{{ monitor.app_name }} · 监控端二维码</figcaption>
          </figure>
          <div class="monitor-copy">
            <span class="monitor-label">网关主机</span>
            <b class="mono">{{ monitor.gateway_host }}</b>
            <span class="monitor-label" style="margin-top:14px">配置字符串</span>
            <code class="config-string">{{ monitor.config_string }}</code>
            <button class="btn btn-primary btn-sm" type="button" @click="copy(monitor.config_string)">复制配置字符串</button>
            <ol class="monitor-steps">
              <li>在挂机手机安装并打开监控端，允许通知使用权。</li>
              <li>扫码，或用“手工配置”粘贴上面的完整字符串。</li>
              <li>保持手机联网、系统时间准确，并给监控端后台运行权限。</li>
            </ol>
          </div>
        </div>
        <div class="callout warn"><span>!</span><div>二维码和配置字符串包含旧版通信密钥，只应交给本商户的挂机手机。不要截图转发到群聊或公开页面。</div></div>
        <div class="monitor-foot">
          <a href="/downloads" target="_blank" rel="noopener" class="btn btn-ghost btn-sm">打开下载中心 ↗</a>
          <a href="/console/app-push" class="btn btn-ghost btn-sm">查看 AppPush 监控</a>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
code { background:#edf0e9; padding:2px 5px; border-radius:4px; font-size:11px; }
.form-actions { display:flex; justify-content:flex-end; gap:8px; }
.apps-actions { flex-wrap:wrap; justify-content:flex-end; }
.app-actions { display:flex; justify-content:flex-end; gap:4px; white-space:nowrap; }
.monitor-state { padding:42px 10px; text-align:center; color:var(--muted); }
.monitor-config { display:grid; gap:16px; }
.monitor-grid { display:grid; grid-template-columns:210px minmax(0,1fr); gap:22px; align-items:start; }
.monitor-qr { margin:0; border:1px solid var(--line); border-radius:14px; background:#f9f7ef; padding:14px; text-align:center; }
.monitor-qr img { display:block; width:100%; max-width:180px; aspect-ratio:1; margin:0 auto; background:#fff; border-radius:8px; image-rendering:pixelated; }
.monitor-qr figcaption { margin-top:10px; color:var(--muted); font-size:11px; line-height:1.6; }
.monitor-copy { display:flex; flex-direction:column; align-items:flex-start; gap:8px; min-width:0; }
.monitor-label { color:var(--muted); font-size:11px; font-weight:650; letter-spacing:.04em; }
.config-string { display:block; width:100%; user-select:all; word-break:break-all; font-size:11px; line-height:1.75; background:#f2f3ea; border:1px solid #dfe4d7; border-radius:9px; padding:10px 12px; color:#264b3b; }
.monitor-steps { margin:5px 0 0; padding-left:19px; color:var(--muted); font-size:12px; line-height:1.85; }
.monitor-foot { display:flex; justify-content:flex-end; gap:8px; flex-wrap:wrap; }
@media (max-width:600px){ .monitor-grid{grid-template-columns:1fr;}.monitor-qr img{max-width:220px;} .app-actions{flex-wrap:wrap;} }
</style>
