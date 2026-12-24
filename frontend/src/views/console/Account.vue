<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { useAuthStore } from '../../stores/auth'
import { fullDt } from '../../utils/format'

const auth = useAuthStore()
const profileSaving = ref(false)
const passwordSaving = ref(false)
const profile = reactive({ display_name: '', email: '', current_password: '' })
const password = reactive({ current_password: '', new_password: '', confirm_password: '' })

const me = computed(() => auth.me)
const isPlatformEntry = computed(() => Boolean(auth.me?.platform_admin_entry))
const emailChanged = computed(
  () => profile.email.trim().toLowerCase() !== (auth.me?.user.email || '').toLowerCase(),
)
const initial = computed(() => (profile.display_name || auth.displayName || 'U').slice(0, 1))
const roleLabel = computed(() => {
  if (auth.me?.active_scope.merchant?.role_label) return auth.me.active_scope.merchant.role_label
  if (auth.me?.platform_admin_entry) return '平台管理入口'
  return '个人账号'
})

function fillProfile() {
  if (!auth.me) return
  profile.display_name = auth.me.user.display_name
  profile.email = auth.me.user.email
  profile.current_password = ''
}

async function saveProfile() {
  if (!auth.me) return
  const displayName = profile.display_name.trim()
  if (!displayName) {
    ElMessage.warning('请输入姓名或昵称')
    return
  }
  const email = profile.email.trim().toLowerCase()
  if (emailChanged.value) {
    if (isPlatformEntry.value) {
      ElMessage.warning('平台管理入口账号的登录邮箱由平台后台维护，不能在此修改')
      return
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
      ElMessage.warning('请输入有效的邮箱地址')
      return
    }
    if (!profile.current_password) {
      ElMessage.warning('修改登录邮箱需要验证当前密码')
      return
    }
  }
  const payload: { display_name: string; email?: string; current_password?: string } = {
    display_name: displayName,
  }
  if (emailChanged.value) {
    payload.email = email
    payload.current_password = profile.current_password
  }
  profileSaving.value = true
  try {
    await http.patch('/auth/profile', payload)
    await auth.fetchMe()
    fillProfile()
    ElMessage.success('个人资料已保存')
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    profileSaving.value = false
  }
}

async function savePassword() {
  if (!password.current_password) {
    ElMessage.warning('请输入当前密码')
    return
  }
  if (password.new_password.length < 8 || password.new_password.length > 72) {
    ElMessage.warning('新密码长度需要在 8 到 72 个字符之间')
    return
  }
  if (/^[\p{L}]+$/u.test(password.new_password) || /^[\p{N}]+$/u.test(password.new_password)) {
    ElMessage.warning('新密码需要同时包含字母和数字')
    return
  }
  if (password.new_password !== password.confirm_password) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  if (password.new_password === password.current_password) {
    ElMessage.warning('新密码不能与当前密码相同')
    return
  }
  passwordSaving.value = true
  try {
    const result = (await http.post('/auth/change-password', {
      current_password: password.current_password,
      new_password: password.new_password,
    })) as unknown as { ok: boolean; revoked_sessions: number }
    password.current_password = ''
    password.new_password = ''
    password.confirm_password = ''
    ElMessage.success(
      result.revoked_sessions > 0
        ? '密码已修改，其他设备上的登录已退出'
        : '密码已修改',
    )
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    passwordSaving.value = false
  }
}

onMounted(fillProfile)
</script>

<template>
  <div v-if="me">
    <div class="page-head">
      <div>
        <span class="eyebrow">Personal account</span>
        <h1>账号设置</h1>
        <p>管理你的个人登录资料和密码。这里的修改只作用于当前账号，不影响所属商户的基础资料。</p>
      </div>
    </div>
    <div class="account-grid">
      <div class="account-main">
        <section class="panel">
          <div class="panel-head"><div><h3>个人资料</h3><p>姓名用于商户控制台和成员列表展示</p></div></div>
          <div class="panel-body">
            <form class="form-grid" @submit.prevent="saveProfile">
              <div class="field">
                <label>姓名 / 昵称 *</label>
                <input v-model="profile.display_name" class="field-input" maxlength="80" autocomplete="name" />
              </div>
              <div class="field">
                <label>登录邮箱 *</label>
                <input
                  v-model="profile.email"
                  class="field-input"
                  type="email"
                  autocomplete="email"
                  :disabled="isPlatformEntry"
                />
                <div class="hint">
                  {{ isPlatformEntry
                    ? '平台管理入口账号的登录邮箱由平台后台维护，不能在此修改。'
                    : '登录邮箱同时是登录账号；修改时需要验证当前密码，保存后下次请用新邮箱登录。' }}
                </div>
              </div>
              <div v-if="!isPlatformEntry && emailChanged" class="field full">
                <label>当前密码 *</label>
                <input
                  v-model="profile.current_password"
                  class="field-input"
                  type="password"
                  autocomplete="current-password"
                  placeholder="修改登录邮箱需要验证当前密码"
                />
              </div>
              <div class="full form-actions">
                <button class="btn btn-primary" :disabled="profileSaving">
                  {{ profileSaving ? '保存中…' : '保存资料' }}
                </button>
              </div>
            </form>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head"><div><h3>修改密码</h3><p>修改后，当前设备保持登录，其他设备上的会话会立即退出</p></div></div>
          <div class="panel-body">
            <form class="form-grid" @submit.prevent="savePassword">
              <div class="field full">
                <label>当前密码 *</label>
                <input
                  v-model="password.current_password"
                  class="field-input"
                  type="password"
                  autocomplete="current-password"
                />
              </div>
              <div class="field">
                <label>新密码 *</label>
                <input
                  v-model="password.new_password"
                  class="field-input"
                  type="password"
                  autocomplete="new-password"
                />
                <div class="hint">8–72 个字符，同时包含字母和数字</div>
              </div>
              <div class="field">
                <label>确认新密码 *</label>
                <input
                  v-model="password.confirm_password"
                  class="field-input"
                  type="password"
                  autocomplete="new-password"
                />
              </div>
              <div class="full form-actions">
                <button class="btn btn-primary" :disabled="passwordSaving">
                  {{ passwordSaving ? '提交中…' : '修改密码' }}
                </button>
              </div>
            </form>
          </div>
        </section>
      </div>

      <aside class="account-side">
        <div class="panel">
          <div class="panel-body account-summary">
            <span class="summary-avatar">{{ initial }}</span>
            <h3>{{ auth.displayName || '—' }}</h3>
            <p>{{ me.user.email }}</p>
            <div class="info-line"><span>注册时间</span><span>{{ fullDt(me.user.created_at) }}</span></div>
            <div class="info-line"><span>最近登录</span><span>{{ fullDt(me.user.last_login_at) }}</span></div>
            <div class="info-line"><span>所属商户</span><span>{{ me.memberships.length }} 家</span></div>
            <div class="info-line"><span>当前身份</span><span>{{ roleLabel }}</span></div>
            <p v-if="me.platform_admin_entry" class="summary-note">此账号同时用于进入独立平台运营后台；登录邮箱需要与平台员工账号一致，因此不能在此修改。</p>
          </div>
        </div>
        <div class="callout info">
          <span>i</span>
          <div>商户名称、联系人等属于商户资料，由有权限的成员在“商户设置”中修改；这里只修改你个人的姓名、登录邮箱和密码。</div>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.account-grid { display:grid; grid-template-columns:minmax(0,1.35fr) minmax(260px,.65fr); gap:16px; align-items:start; }
.account-main { display:flex; flex-direction:column; gap:16px; }
.form-actions { display:flex; justify-content:flex-end; }
.account-summary { text-align:center; }
.summary-avatar { display:inline-grid; place-items:center; width:56px; height:56px; border-radius:16px; background:#e6d8c9; color:#29483b; font-weight:700; font-size:20px; }
.account-summary h3 { font-family:var(--serif); font-size:21px; margin:12px 0 4px; }
.account-summary > p { color:var(--muted); font-size:11px; margin:0 0 18px; word-break:break-all; }
.info-line { display:flex; justify-content:space-between; gap:15px; padding:10px 0; font-size:11px; color:var(--muted); border-bottom:1px solid #f0efe7; text-align:left; }
.info-line:last-child { border:0; }
.info-line span:last-child { color:var(--ink); text-align:right; }
.summary-note { margin:14px 0 0 !important; text-align:left; line-height:1.65; font-size:11px !important; color:var(--muted); }
.field-input:disabled { background:#f2f1ea; color:var(--muted); cursor:not-allowed; }
@media(max-width:900px){ .account-grid { grid-template-columns:1fr; } }
</style>
