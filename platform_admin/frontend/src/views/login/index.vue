<template>
  <div class="login-page">
    <div class="glow glow-a" />
    <div class="glow glow-b" />

    <div class="login-shell">
      <section class="intro">
        <div class="intro-badge">WEIMAPAY · PLATFORM CONSOLE</div>
        <h1>微码支付<br>平台运营后台</h1>
        <p class="intro-sub">
          面向平台员工的管理后台。商户审核、支付渠道、全平台交易、二维码资产和审计都集中在这里；
          商户自己的应用、成员和经营工作台使用独立入口。
        </p>
        <ul class="feature-list">
          <li><span>01</span> 商户审核与平台渠道管理</li>
          <li><span>02</span> 跨商户支付、退款、通知与二维码</li>
          <li><span>03</span> 平台账号采用独立登录、RBAC 与操作留痕</li>
          <li><span>04</span> 不包含任何商户工作空间或代客密钥配置入口</li>
        </ul>
      </section>

      <section class="login-card">
        <div class="card-head">
          <h2>欢迎回来</h2>
          <p>请使用平台员工账号登录独立后台</p>
        </div>
        <el-form ref="formRef" :model="form" :rules="rules" size="large" @keyup.enter="onSubmit">
          <el-form-item prop="username">
            <el-input
              v-model="form.username"
              placeholder="用户名"
              aria-label="用户名"
              autocomplete="username"
              clearable
            >
              <template #prefix><el-icon><User /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-form-item prop="password">
            <el-input
              v-model="form.password"
              type="password"
              placeholder="密码"
              aria-label="密码"
              autocomplete="current-password"
              show-password
            >
              <template #prefix><el-icon><Lock /></el-icon></template>
            </el-input>
          </el-form-item>
          <el-button type="primary" class="submit" :loading="loading" @click="onSubmit">
            登 录
          </el-button>
        </el-form>
        <div v-if="isDev" class="hint">
          开发账号 <code>admin@weimapay.local</code> / <code>Admin@123456</code>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const formRef = ref<FormInstance>()
const loading = ref(false)
const isDev = import.meta.env.DEV
const form = reactive({
  username: isDev ? 'admin@weimapay.local' : '',
  password: isDev ? 'Admin@123456' : '',
})

const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

async function onSubmit() {
  if (loading.value || !formRef.value) return
  loading.value = true
  try {
    const valid = await formRef.value.validate().catch(() => false)
    if (!valid) return
    await auth.login({ ...form })
    ElMessage.success('登录成功')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.push(redirect)
  } catch {
    // The response interceptor presents authentication and network errors.
  } finally {
    loading.value = false
  }
}
</script>

<style scoped lang="scss">
.login-page {
  position: relative;
  display: flex;
  min-height: 100vh;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  background:
    radial-gradient(circle at 15% 20%, #1d4ed8 0%, transparent 38%),
    radial-gradient(circle at 85% 80%, #0891b2 0%, transparent 35%),
    linear-gradient(135deg, #0b1220 0%, #101c33 55%, #0b1220 100%);
  padding: 24px;
}

.glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(90px);
  opacity: 0.45;
  pointer-events: none;
}

.glow-a {
  width: 420px;
  height: 420px;
  top: -120px;
  right: 8%;
  background: #2563eb;
}

.glow-b {
  width: 360px;
  height: 360px;
  bottom: -140px;
  left: 4%;
  background: #06b6d4;
}

.login-shell {
  position: relative;
  z-index: 1;
  display: grid;
  width: min(1040px, 100%);
  grid-template-columns: 1.15fr 0.85fr;
  gap: 48px;
  align-items: center;
}

.intro {
  color: #e2e8f0;
}

.intro-badge {
  display: inline-block;
  margin-bottom: 18px;
  padding: 6px 12px;
  border: 1px solid rgba(148, 163, 184, 0.35);
  border-radius: 2px;
  color: #93c5fd;
  font-size: 11px;
  letter-spacing: 2px;
}

.intro h1 {
  margin: 0;
  font-size: clamp(34px, 4vw, 52px);
  font-weight: 800;
  letter-spacing: -0.03em;
  line-height: 1.08;
}

.intro-sub {
  max-width: 480px;
  margin: 18px 0 30px;
  color: #94a3b8;
  font-size: 14px;
  line-height: 1.8;
}

.feature-list {
  display: grid;
  gap: 12px;
  padding: 0;
  margin: 0;
  list-style: none;

  li {
    display: flex;
    align-items: center;
    gap: 12px;
    color: #cbd5e1;
    font-size: 13px;
  }

  span {
    display: inline-flex;
    width: 30px;
    height: 30px;
    align-items: center;
    justify-content: center;
    border-radius: 3px;
    background: rgba(37, 99, 235, 0.22);
    border: 1px solid rgba(59, 130, 246, 0.35);
    color: #93c5fd;
    font-size: 11px;
    font-weight: 700;
  }
}

.login-card {
  padding: 36px 34px 28px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 4px;
  background: rgba(15, 23, 42, 0.78);
  box-shadow: 0 30px 80px rgba(2, 6, 23, 0.55);
  backdrop-filter: blur(18px);
}

.card-head h2 {
  margin: 0;
  color: #f8fafc;
  font-size: 24px;
  letter-spacing: -0.02em;
}

.card-head p {
  margin: 8px 0 26px;
  color: #94a3b8;
  font-size: 13px;
}

.submit {
  width: 100%;
  height: 44px;
  margin-top: 4px;
  border: none;
  font-weight: 600;
  letter-spacing: 6px;
  background: linear-gradient(135deg, #2563eb, #06b6d4);
}

.hint {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px dashed rgba(148, 163, 184, 0.2);
  color: #64748b;
  font-size: 12px;
  text-align: center;

  code {
    padding: 2px 6px;
    border-radius: 2px;
    background: rgba(148, 163, 184, 0.12);
    color: #cbd5e1;
  }
}

:deep(.el-form-item) {
  margin-bottom: 18px;
}

:deep(.el-input__wrapper) {
  background: rgba(15, 23, 42, 0.55);
  box-shadow: 0 0 0 1px rgba(148, 163, 184, 0.22) inset;
}

:deep(.el-input__inner) {
  color: #e2e8f0;
}

:deep(.el-input__prefix) {
  color: #64748b;
}

@media (max-width: 900px) {
  .login-shell {
    grid-template-columns: 1fr;
    gap: 28px;
  }

  .intro {
    text-align: center;
  }

  .intro-sub {
    margin-left: auto;
    margin-right: auto;
  }

  .feature-list {
    display: none;
  }
}
</style>
