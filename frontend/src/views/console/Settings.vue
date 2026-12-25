<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import { useAuthStore } from '../../stores/auth'
import { merchantStatus, statusTagType } from '../../utils/format'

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
  try {
    await http.patch(`/console/merchants/${auth.merchant.id}`, form)
    await auth.fetchMe()
    ElMessage.success('商户资料已保存')
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    saving.value = false
  }
}
onMounted(load)
</script>

<template>
  <div v-if="auth.merchant" class="console-page">
    <ConsolePageHeader
      title="商户设置"
      description="保持联系信息准确，方便我们在审核、通知或异常处理时联系到你。这里不需要上传证件和合同材料。"
    />
    <div class="settings-grid">
      <section class="console-card settings-form-card">
        <div class="console-card__head"><div><h3>基础资料</h3><p>商户名称会用于之后新建订单中的商户展示</p></div></div>
        <form class="console-form-grid" @submit.prevent="save">
          <div class="console-form-item full">
            <label>商户名称 *</label>
            <el-input v-model="form.name" maxlength="100" />
          </div>
          <div class="console-form-item">
            <label>联系人</label>
            <el-input v-model="form.contact_name" maxlength="80" />
          </div>
          <div class="console-form-item">
            <label>联系电话</label>
            <el-input v-model="form.contact_phone" maxlength="40" />
          </div>
          <div class="console-form-item full">
            <label>联系邮箱</label>
            <el-input v-model="form.contact_email" type="email" />
          </div>
          <div class="console-form-item full">
            <label>备注</label>
            <el-input v-model="form.remark" type="textarea" :rows="3" maxlength="500" placeholder="业务说明或其他备注" />
          </div>
          <div class="full console-form-actions">
            <el-button type="primary" native-type="submit" :loading="saving">{{ saving ? '保存中…' : '保存设置' }}</el-button>
          </div>
        </form>
      </section>

      <aside class="settings-side">
        <section class="console-card">
          <div class="console-card__head"><div><h3>{{ auth.merchant.name }}</h3><p>商户资料与状态</p></div></div>
          <div class="settings-status-line">
            <span>当前状态</span>
            <el-tag :type="statusTagType(auth.merchant.status)" size="small">{{ merchantStatus[auth.merchant.status] || auth.merchant.status }}</el-tag>
          </div>
          <div class="console-detail-list">
            <div><span>商户编号</span><b class="console-mono">{{ auth.merchant.public_id }}</b></div>
            <div><span>我的角色</span><b>{{ auth.merchant.role_label || auth.merchant.role || '—' }}</b></div>
            <div><span>审核说明</span><b>{{ auth.merchant.review_reason || '—' }}</b></div>
          </div>
        </section>
        <el-alert
          class="console-alert"
          type="info"
          :closable="false"
          show-icon
          title="实名和资质材料由实际签约的支付渠道办理；这里主要保留联系信息和必要的渠道参考号。"
        />
      </aside>
    </div>
  </div>
</template>

<style scoped>
.settings-grid { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(280px, 0.7fr); gap: 16px; align-items: start; }
.settings-form-card .console-card__head { margin-bottom: 16px; }
.settings-side { display: flex; flex-direction: column; gap: 14px; }
.settings-status-line { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 12px; margin-bottom: 4px; color: var(--console-text-3); font-size: 12px; border-bottom: 1px solid var(--console-border); }
.settings-side .console-detail-list b { max-width: 70%; word-break: break-word; }
@media (max-width: 900px) {
  .settings-grid { grid-template-columns: 1fr; }
}
</style>
