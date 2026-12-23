<template>
  <div class="error-page">
    <div class="code">403</div>
    <h2>没有访问权限</h2>
    <p>当前账号无权访问该页面，请联系管理员分配权限。</p>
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
  color: #d97706;
  opacity: 0.9;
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
