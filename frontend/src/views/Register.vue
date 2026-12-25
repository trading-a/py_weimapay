<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AuthFrame from '../components/AuthFrame.vue'
import http from '../api/http'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const router = useRouter()
const form = reactive({ display_name: '', email: '', merchant_name: '', password: '', confirm: '' })
const loading = ref(false)
const error = ref('')
const allowMerchantRegistration = ref(true)

const subtitle = computed(() =>
  allowMerchantRegistration.value
    ? '先创建账号。填写商户名称会同时生成一份待审核的商户申请，审核通过后开启正式收款。'
    : '当前仅开放账号注册，暂未开放新商户注册。注册后可登录并等待已有商户邀请你加入；已有账号可直接登录。',
)

onMounted(async () => {
  try {
    const site = (await http.get('/site')) as any
    allowMerchantRegistration.value = site.features?.allow_merchant_registration !== false
  } catch {
    // Keep the form usable; the backend remains the final authority.
  }
})

async function submit() {
  error.value = ''
  if (!form.display_name || !form.email || !form.password) { error.value = '请填写姓名、邮箱和密码'; return }
  if (form.password.length < 8 || form.password.length > 72 || (!/[A-Za-z]/.test(form.password)) || (!/\d/.test(form.password))) {
    error.value = '密码需要 8 到 72 位，并同时包含字母和数字'; return
  }
  if (form.password !== form.confirm) { error.value = '两次输入的密码不一致'; return }
  loading.value = true
  try {
    const merchantName = allowMerchantRegistration.value ? form.merchant_name.trim() : ''
    await auth.register({ email: form.email.trim(), password: form.password, display_name: form.display_name.trim(), merchant_name: merchantName || undefined })
    ElMessage.success(merchantName ? '账号和商户申请已创建' : '账号创建成功')
    await router.push('/console')
  } catch (e) { error.value = (e as Error).message } finally { loading.value = false }
}
</script>

<template>
  <AuthFrame eyebrow="Create your workspace" title="开始使用微码支付" :subtitle="subtitle">
    <form class="auth-form" @submit.prevent="submit">
      <div class="two"><div class="auth-field"><label>姓名或称呼</label><input v-model="form.display_name" autocomplete="name" placeholder="如何称呼你" /></div><div class="auth-field"><label>邮箱地址</label><input v-model="form.email" type="email" autocomplete="email" placeholder="name@company.com" /></div></div>
      <div v-if="allowMerchantRegistration" class="auth-field"><label>商户名称 <em>可选</em></label><input v-model="form.merchant_name" placeholder="例如：青禾数字服务" /><small>之后也可以在控制台创建或加入其他商户</small></div>
      <div v-else class="registration-closed">
        <strong>当前仅开放账号注册</strong>
        <span>平台暂未开放新商户注册。你可以先创建账号，已有商户邀请你加入后即可使用对应的工作空间。</span>
      </div>
      <div class="two"><div class="auth-field"><label>设置密码</label><input v-model="form.password" type="password" autocomplete="new-password" placeholder="至少 8 位" /></div><div class="auth-field"><label>确认密码</label><input v-model="form.confirm" type="password" autocomplete="new-password" placeholder="再次输入" /></div></div>
      <div v-if="error" class="auth-error">{{ error }}</div>
      <button class="btn btn-primary btn-block auth-submit" :disabled="loading">{{ loading ? '正在创建…' : '创建账号' }} <span>→</span></button>
      <p class="auth-switch">已经有账号？<router-link to="/login">直接登录</router-link></p>
    </form>
  </AuthFrame>
</template>

<style scoped>
.auth-form { display:flex; flex-direction:column; gap:15px; }
.auth-field label { display:block; font-size:12px; color:#4f5e53; font-weight:650; margin-bottom:7px; }
.auth-field label em { font-style:normal; font-weight:400; color:#9aa39b; margin-left:5px; }
.auth-field input { width:100%; padding:11px 12px; border:1px solid var(--line); background:#fff; border-radius:10px; outline:none; font-size:13px; transition:.15s; }
.auth-field input:focus { border-color:#6c9b86; box-shadow:0 0 0 3px rgba(38,129,98,.1); }
.auth-field small { display:block; color:#939c94; font-size:10px; margin-top:5px; }
.two { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
.auth-error { background:#fbebe7; color:#95382e; border-radius:9px; padding:10px 12px; font-size:12px; line-height:1.6; }
.registration-closed { display:flex; flex-direction:column; gap:4px; background:#fff7e8; color:#8a5b12; border:1px solid #f0dbb3; border-radius:9px; padding:10px 12px; font-size:12px; line-height:1.6; }
.auth-submit { margin-top:4px; padding:12px 18px; } .auth-submit span { font-size:16px; }
.auth-switch { text-align:center; color:var(--muted); font-size:12px; margin:2px 0 0; } .auth-switch a { color:var(--green-700); font-weight:650; margin-left:4px; }
@media(max-width:480px){.two{grid-template-columns:1fr}}
</style>
