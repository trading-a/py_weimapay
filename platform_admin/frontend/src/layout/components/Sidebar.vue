<template>
  <aside class="sidebar" :class="{ collapsed: app.collapsed }">
    <div class="brand">
      <div class="brand-mark">码</div>
      <transition name="fade">
        <div v-if="!app.collapsed" class="brand-text">
          <strong>微码运营</strong>
          <span>PLATFORM CONSOLE</span>
        </div>
      </transition>
    </div>
    <el-scrollbar class="menu-scroll">
      <el-menu
        :default-active="route.path"
        :default-openeds="openedMenus"
        :collapse="app.collapsed"
        :collapse-transition="false"
        router
        background-color="transparent"
        text-color="#cbd5e1"
        active-text-color="#ffffff"
      >
        <SidebarItem v-for="item in visibleMenus" :key="item.id" :item="item" />
      </el-menu>
    </el-scrollbar>
    <div v-if="!app.collapsed" class="sidebar-footer">平台运营后台 · 独立账号体系</div>
  </aside>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import SidebarItem from './SidebarItem.vue'
import { useAppStore } from '@/stores/app'
import { usePermissionStore } from '@/stores/permission'
import type { RouteItem } from '@/api/types'

const app = useAppStore()
const permission = usePermissionStore()
const route = useRoute()

function prune(nodes: RouteItem[]): RouteItem[] {
  const result: RouteItem[] = []
  for (const node of nodes) {
    if (node.visible === false) continue
    const children = node.children ? prune(node.children) : []
    if (children.length) {
      result.push({ ...node, children })
    } else if (node.path && node.component) {
      result.push({ ...node, children: undefined })
    }
  }
  return result
}

const visibleMenus = computed(() => prune(permission.menuTree))

const openedMenus = computed(() => {
  const indexes: string[] = []
  const walk = (nodes: RouteItem[]) => {
    for (const node of nodes) {
      if (node.children && node.children.length) {
        indexes.push(node.path || `dir-${node.id}`)
        walk(node.children)
      }
    }
  }
  walk(visibleMenus.value)
  return indexes
})
</script>

<style scoped lang="scss">
.sidebar {
  display: flex;
  width: 220px;
  flex-shrink: 0;
  flex-direction: column;
  background: linear-gradient(180deg, #1e293b 0%, #0f172a 100%);
  transition: width 0.2s ease;
  overflow: hidden;

  &.collapsed {
    width: 64px;

    .brand {
      justify-content: center;
      padding: 0;
    }

    .sidebar-footer {
      display: none;
    }
  }
}

.brand {
  display: flex;
  height: 60px;
  align-items: center;
  gap: 10px;
  padding: 0 16px;
  border-bottom: 1px solid rgba(148, 163, 184, 0.12);
}

.brand-mark {
  display: flex;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  background: linear-gradient(135deg, #3b82f6, #06b6d4);
  color: #fff;
  font-weight: 800;
  font-size: 18px;
}

.brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.15;
  color: #f8fafc;

  strong {
    font-size: 15px;
    letter-spacing: 0.3px;
  }

  span {
    font-size: 11px;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 1.5px;
  }
}

.menu-scroll {
  flex: 1;
  padding: 10px 8px;
}

.sidebar-footer {
  padding: 12px 16px;
  color: #64748b;
  font-size: 11px;
  border-top: 1px solid rgba(148, 163, 184, 0.12);
}

:deep(.el-menu) {
  border-right: none;
}

:deep(.el-menu-item),
:deep(.el-sub-menu__title) {
  height: 44px;
  border-radius: 4px;
  margin-bottom: 4px;
}

:deep(.el-menu-item.is-active) {
  background: linear-gradient(90deg, rgba(37, 99, 235, 0.9), rgba(37, 99, 235, 0.55)) !important;
  font-weight: 600;
}

:deep(.el-menu-item:hover),
:deep(.el-sub-menu__title:hover) {
  background: rgba(148, 163, 184, 0.12) !important;
}

:deep(.el-menu--collapse .el-menu-item) {
  justify-content: center;
  padding: 0 !important;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.15s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
