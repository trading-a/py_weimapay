<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { useAuthStore } from '../../stores/auth'
import { dt } from '../../utils/format'

const auth = useAuthStore()
const items = ref<any[]>([])
const loading = ref(false)
const invite = reactive({ email: '', role: 'viewer' })
const inviteOpen = ref(false)
const merchantId = computed(() => auth.merchant?.id)
const canManage = computed(() => auth.can('merchant:members:manage'))
const roleLabels: Record<string, string> = { owner: '所有者', finance: '财务', developer: '开发者', viewer: '只读成员' }

async function load() {
  if (!merchantId.value) return
  loading.value = true
  try { items.value = (await http.get(`/console/merchants/${merchantId.value}/members`) as any).items } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
async function sendInvite() {
  if (!invite.email.trim()) { ElMessage.warning('请输入已注册用户的邮箱'); return }
  try { await http.post(`/console/merchants/${merchantId.value}/members`, invite); ElMessage.success('成员已添加'); inviteOpen.value = false; invite.email = ''; await load() } catch (e) { ElMessage.error((e as Error).message) }
}
async function changeRole(member: any, role: string) {
  try { await http.patch(`/console/merchants/${merchantId.value}/members/${member.id}`, { role }); ElMessage.success('成员角色已更新'); await load(); await auth.fetchMe() } catch (e) { ElMessage.error((e as Error).message); await load() }
}
onMounted(load)
</script>

<template>
  <div>
    <div class="page-head">
      <div><span class="eyebrow">People & access</span><h1>成员管理</h1><p>同一商户下的成员按角色获得权限。开发者管理接入，财务处理退款，所有者负责成员和商户设置。</p></div>
      <div class="actions"><button v-if="canManage" class="btn btn-primary btn-sm" @click="inviteOpen = true">＋ 添加成员</button></div>
    </div>
    <div class="callout info" style="margin-bottom:16px"><span>i</span><div>添加成员前，对方需要先注册账号并记住注册邮箱。成员只会访问当前商户，角色决定能查看和管理哪些功能；商户必须至少保留一个所有者。</div></div>
    <section class="panel">
      <div class="panel-head"><div><h3>{{ auth.merchant?.name }} 的成员</h3><p>{{ items.length }} 位成员</p></div></div>
      <div class="data-table-wrap"><table class="data-table" v-loading="loading">
        <thead><tr><th>成员</th><th>邮箱</th><th>角色</th><th>加入时间</th></tr></thead>
        <tbody>
          <tr v-for="m in items" :key="m.id"><td><div class="member-cell"><span>{{ m.display_name.slice(0,1) }}</span><b>{{ m.display_name }}<small v-if="m.user_id === auth.me?.user.id">（你）</small></b></div></td><td class="muted">{{ m.email }}</td><td><select v-if="canManage" class="role-select" :value="m.role" @change="changeRole(m, ($event.target as HTMLSelectElement).value)"><option v-for="(label, key) in roleLabels" :key="key" :value="key">{{ label }}</option></select><span v-else class="tag plain neutral">{{ roleLabels[m.role] || m.role }}</span></td><td class="muted">{{ dt(m.created_at) }}</td></tr>
        </tbody>
      </table></div>
    </section>
    <el-dialog v-model="inviteOpen" title="添加商户成员" width="420px">
            <div class="field" style="margin-bottom:15px"><label>注册邮箱</label><input v-model="invite.email" class="field-input" type="email" placeholder="member@company.com" /><div class="hint">对方必须先自行注册账号；系统不会通过邮件发送默认密码。</div></div>
      <div class="field"><label>角色</label><select v-model="invite.role" class="field-select"><option v-for="(label, key) in roleLabels" :key="key" :value="key">{{ label }}</option></select></div>
      <template #footer><button class="btn btn-ghost" @click="inviteOpen=false">取消</button><button class="btn btn-primary" style="margin-left:8px" @click="sendInvite">添加成员</button></template>
    </el-dialog>
  </div>
</template>
<style scoped>
.member-cell { display:flex; align-items:center; gap:10px; }.member-cell > span { width:29px; height:29px; display:grid; place-items:center; background:#e5ede5; color:#315a46; border-radius:9px; font-size:11px; font-weight:700; }.member-cell b { font-size:12px; font-weight:650; }.member-cell small { color:var(--muted); font-weight:400; margin-left:3px; }
.role-select { border:1px solid var(--line); background:#fff; border-radius:8px; padding:6px 23px 6px 9px; font-size:12px; outline:none; }
</style>
