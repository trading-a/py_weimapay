<template>
  <div class="sso-page">
    <div class="sso-card">
      <div class="sso-mark">码</div>
      <h1>{{ error ? '平台管理入口无法使用' : '正在进入平台运营后台' }}</h1>
      <p v-if="!error">正在使用商户门户签发的短时登录凭据，请稍候…</p>
      <template v-else>
        <p>{{ error }}</p>
        <el-button type="primary" @click="$router.replace('/login')">前往平台员工登录</el-button>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { usePermissionStore } from '@/stores/permission'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const permission = usePermissionStore()
const error = ref('')

onMounted(async () => {
  const token = typeof route.query.token === 'string' ? route.query.token : ''
  if (!token) {
    error.value = '缺少平台管理入口凭据，请从商户门户重新点击“平台管理”。'
    return
  }
  try {
    await auth.handoffLogin(token)
    permission.reset()
    await auth.fetchMe()
    await permission.generateRoutes()
    permission.addRoutes(router)
    const target = permission.routes.some((item) => item.path === '/dashboard') ? '/dashboard' : permission.homePath()
    await router.replace(target)
  } catch (e) {
    auth.reset()
    error.value = (e as Error).message || '平台管理入口登录失败'
  }
})
</script>

<style scoped>
.sso-page { min-height: 100vh; display: grid; place-items: center; background: radial-gradient(circle at 20% 20%, #174b3b, #0c2e25 55%, #071d17); }
.sso-card { width: min(480px, calc(100% - 36px)); background: #fbfaf3; border-radius: 18px; padding: 42px 36px; text-align: center; box-shadow: 0 30px 80px rgba(0,0,0,.28); }
.sso-mark { width: 52px; height: 52px; margin: 0 auto 18px; display: grid; place-items: center; border-radius: 14px; background: #cf976b; color: #163d30; font-family: Georgia, serif; font-size: 28px; font-weight: 700; }
.sso-card h1 { font-family: Georgia, "Times New Roman", serif; font-size: 28px; margin: 0 0 12px; color: #183c2f; }
.sso-card p { line-height: 1.8; color: #718078; font-size: 13px; margin: 0 0 20px; }
</style>

