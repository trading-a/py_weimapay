<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { useAuthStore } from '../../stores/auth'
import { merchantStatus, statusClass } from '../../utils/format'

const auth = useAuthStore()
const saving = ref(false)
const form = reactive({ name: '', contact_name: '', contact_email: '', contact_phone: '', remark: '' })
async function load() {
  const m = auth.merchant
  if (!m) return
  Object.assign(form, { name: m.name, contact_name: m.contact_name, contact_email: m.contact_email, contact_phone: m.contact_phone, remark: m.remark })
}
async function save() {
  if (!auth.merchant) return
  saving.value = true
  try { await http.patch(`/console/merchants/${auth.merchant.id}`, form); await auth.fetchMe(); ElMessage.success('商户资料已保存'); } catch (e) { ElMessage.error((e as Error).message) } finally { saving.value = false }
}
onMounted(load)
</script>

<template>
  <div v-if="auth.merchant">
    <div class="page-head"><div><span class="eyebrow">Merchant profile</span><h1>商户设置</h1><p>保持联系信息准确，方便我们在审核、通知或异常处理时联系到你。这里不需要上传证件和合同材料。</p></div></div>
    <div class="settings-grid">
      <section class="panel form-panel">
      <div class="panel-head"><div><h3>基础资料</h3><p>商户名称会用于之后新建订单中的商户展示</p></div></div>
        <div class="panel-body">
          <form class="form-grid" @submit.prevent="save">
            <div class="field full"><label>商户名称 *</label><input v-model="form.name" class="field-input" maxlength="100" /></div>
            <div class="field"><label>联系人</label><input v-model="form.contact_name" class="field-input" maxlength="80" /></div>
            <div class="field"><label>联系电话</label><input v-model="form.contact_phone" class="field-input" maxlength="40" /></div>
            <div class="field full"><label>联系邮箱</label><input v-model="form.contact_email" class="field-input" type="email" /></div>
            <div class="field full"><label>备注</label><textarea v-model="form.remark" class="field-input" maxlength="500" placeholder="业务说明或其他备注"></textarea></div>
            <div class="full" style="display:flex;justify-content:flex-end"><button class="btn btn-primary" :disabled="saving">{{ saving ? '保存中…' : '保存设置' }}</button></div>
          </form>
        </div>
      </section>
      <aside class="side-info">
        <div class="panel"><div class="panel-body">
          <span class="eyebrow">Merchant status</span><h3>{{ auth.merchant.name }}</h3>
          <div class="status-line"><span>当前状态</span><span class="tag" :class="statusClass(auth.merchant.status)">{{ merchantStatus[auth.merchant.status] || auth.merchant.status }}</span></div>
          <div class="info-line"><span>商户编号</span><code>{{ auth.merchant.public_id }}</code></div>
          <div class="info-line"><span>我的角色</span><b>{{ auth.merchant.role_label || auth.merchant.role || '—' }}</b></div>
          <div class="info-line"><span>审核说明</span><span>{{ auth.merchant.review_reason || '—' }}</span></div>
        </div></div>
      <div class="callout info"><span>i</span><div>实名和资质材料由实际签约的支付渠道办理；这里主要保留联系信息和必要的渠道参考号。</div></div>
      </aside>
    </div>
  </div>
</template>
<style scoped>
.settings-grid { display:grid; grid-template-columns:minmax(0,1.3fr) minmax(270px,.7fr); gap:16px; align-items:start; }
.side-info { display:flex; flex-direction:column; gap:14px; }.side-info h3 { font-family:var(--serif); font-size:21px; font-weight:600; margin:11px 0 22px; }
.status-line { display:flex; justify-content:space-between; align-items:center; padding-bottom:15px; border-bottom:1px solid #efeee6; margin-bottom:7px; font-size:12px; color:var(--muted); }
.info-line { display:flex; justify-content:space-between; gap:15px; padding:10px 0; font-size:11px; color:var(--muted); border-bottom:1px solid #f0efe7; }.info-line:last-child{border:0}.info-line b{color:var(--ink)}.info-line code{font-size:10px;color:#506959}
@media(max-width:900px){.settings-grid{grid-template-columns:1fr}}
</style>
