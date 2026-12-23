<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AuthFrame from '../components/AuthFrame.vue'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const form = reactive({ email: '', password: '' })
const loading = ref(false)
const error = ref('')

async function submit() {
  error.value = ''
  if (!form.email || !form.password) { error.value = '请输入邮箱和密码'; return }
  loading.value = true
  try {
    await auth.login(form.email.trim(), form.password)
    ElMessage.success('欢迎回来')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/console'
    await router.push(redirect.startsWith('/') ? redirect : '/console')
  } catch (e) {
    error.value = (e as Error).message
  } finally { loading.value = false }
}
</script>

<template>
  <AuthFrame eyebrow="Welcome back" title="登录控制台" subtitle="使用注册邮箱登录，在同一个控制台管理商户、支付和统计数据。">
    <form class="auth-form" @submit.prevent="submit">
      <div class="auth-field"><label>邮箱地址</label><input v-model="form.email" type="email" autocomplete="email" placeholder="name@company.com" /></div>
      <div class="auth-field"><label>密码</label><input v-model="form.password" type="password" autocomplete="current-password" placeholder="输入登录密码" /></div>
      <div v-if="error" class="auth-error">{{ error }}</div>
      <button class="btn btn-primary btn-block auth-submit" :disabled="loading">{{ loading ? '正在登录…' : '登录' }} <span>→</span></button>
      <p class="auth-switch">还没有账号？<router-link to="/register">注册并创建商户</router-link></p>
    </form>
    <div class="auth-note"><span>i</span> 这里是商户工作台登录入口。平台员工账号和平台运营后台与商户端独立。</div>
  </AuthFrame>
</template>

<style scoped>
.auth-form { display:flex; flex-direction:column; gap:17px; }
.auth-field label { display:block; font-size:12px; color:#4f5e53; font-weight:650; margin-bottom:7px; }
.auth-field input { width:100%; padding:12px 13px; border:1px solid var(--line); background:#fff; border-radius:10px; outline:none; font-size:13px; transition:.15s; }
.auth-field input:focus { border-color:#6c9b86; box-shadow:0 0 0 3px rgba(38,129,98,.1); }
.auth-error { background:#fbebe7; color:#95382e; border-radius:9px; padding:10px 12px; font-size:12px; line-height:1.6; }
.auth-submit { margin-top:6px; padding:13px 18px; }
.auth-submit span { font-size:16px; }
.auth-switch { text-align:center; color:var(--muted); font-size:12px; margin:5px 0 0; } .auth-switch a { color:var(--green-700); font-weight:650; margin-left:4px; }
.auth-note { display:flex; gap:8px; align-items:flex-start; margin-top:25px; padding-top:18px; border-top:1px solid var(--line); color:#879188; font-size:11px; line-height:1.65; }
.auth-note span { display:grid; place-items:center; width:16px; height:16px; border:1px solid #b9c4ba; border-radius:50%; flex:0 0 auto; font-family:Georgia,serif; font-size:10px; }
</style>
