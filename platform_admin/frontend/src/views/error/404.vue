<template>
  <div class="error-page">
    <div class="code">404</div>
    <h2>页面不存在</h2>
    <p>你访问的页面可能已被移除，或者没有访问权限。</p>
    <el-button type="primary" @click="router.push('/')">返回首页</el-button>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'
const router = useRouter()
</script>

<style scoped>
.error-page {
  display: flex;
  min-height: 70vh;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: var(--text-2);
}
.code {
  font-size: 90px;
  font-weight: 800;
  letter-spacing: -4px;
  color: var(--primary);
  opacity: 0.85;
}
h2 {
  margin: 0;
  color: var(--text-1);
}
p {
  margin: 0 0 12px;
  color: var(--text-3);
}
</style>
