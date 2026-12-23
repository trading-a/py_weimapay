<template>
  <header class="navbar">
    <div class="navbar-left">
      <el-button
        text
        class="collapse-btn"
        aria-label="折叠或展开侧边栏"
        @click="app.toggleSidebar"
      >
        <el-icon :size="18"><Expand v-if="app.collapsed" /><Fold v-else /></el-icon>
      </el-button>
      <el-breadcrumb separator="/">
        <el-breadcrumb-item :to="{ path: '/' }">首页</el-breadcrumb-item>
        <el-breadcrumb-item v-for="item in breadcrumbs" :key="item.id">
          {{ item.name }}
        </el-breadcrumb-item>
      </el-breadcrumb>
    </div>

    <div class="navbar-right">
      <a class="doc-link" :href="docsUrl" target="_blank" rel="noopener">商户接口文档 ↗</a>
      <el-tooltip :content="app.dark ? '切换到浅色' : '切换到暗色'" placement="bottom">
        <el-button
          text
          class="icon-btn"
          aria-label="切换明暗主题"
          @click="app.toggleDark"
        >
          <el-icon :size="18"><Sunny v-if="app.dark" /><Moon v-else /></el-icon>
        </el-button>
      </el-tooltip>

      <el-dropdown trigger="click" @command="onCommand">
        <div class="user-chip">
          <el-avatar :size="30" class="avatar">{{ initial }}</el-avatar>
          <span class="user-name">{{ auth.displayName }}</span>
          <el-icon><ArrowDown /></el-icon>
        </div>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="profile">个人中心</el-dropdown-item>
            <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>
  </header>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'
import { usePermissionStore } from '@/stores/permission'
import { useTabsStore } from '@/stores/tabs'

const app = useAppStore()
const auth = useAuthStore()
const permission = usePermissionStore()
const tabs = useTabsStore()
const route = useRoute()
const router = useRouter()

const breadcrumbs = computed(() => {
  const items = permission.trail(route.path)
  if (items.length) return items
  return route.meta.title ? [{ id: 0, name: String(route.meta.title) }] : []
})

const initial = computed(() => (auth.displayName || 'A').slice(0, 1).toUpperCase())
const docsUrl = import.meta.env.VITE_MERCHANT_PORTAL_URL || 'http://127.0.0.1:8000/docs'

async function onCommand(command: string) {
  if (command === 'profile') {
    router.push('/profile')
    return
  }
  if (command === 'logout') {
    try {
      await ElMessageBox.confirm('确定退出当前登录吗？', '提示', { type: 'warning' })
    } catch {
      return
    }
    permission.removeRoutes(router)
    tabs.reset()
    await auth.logout()
    router.push('/login')
  }
}
</script>

<style scoped lang="scss">
.navbar {
  display: flex;
  height: 60px;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px 0 12px;
  background: var(--panel);
  border-bottom: 1px solid var(--border);
}

.navbar-left,
.navbar-right {
  display: flex;
  align-items: center;
  gap: 14px;
}
.doc-link { color: #4d6a5d; font-size: 13px; text-decoration: none; }
.doc-link:hover { color: #1d7656; }

.navbar-left {
  min-width: 0;
}

.collapse-btn,
.icon-btn {
  color: var(--text-2);
}

.user-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.15s ease;

  &:hover {
    background: var(--hover-bg);
  }
}

.avatar {
  background: linear-gradient(135deg, #2563eb, #06b6d4);
  color: #fff;
  font-weight: 700;
}

.user-name {
  color: var(--text-1);
  font-size: 13px;
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

:deep(.el-breadcrumb__inner) {
  color: var(--text-2);
  font-weight: 400;
}

:deep(.el-breadcrumb__item:last-child .el-breadcrumb__inner) {
  color: var(--text-1);
  font-weight: 600;
}
</style>
