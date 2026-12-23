<template>
  <div class="tabs-bar">
    <el-tabs
      :model-value="route.path"
      type="card"
      class="tabs"
      @tab-click="onClick"
      @tab-remove="onRemove"
    >
      <el-tab-pane
        v-for="tab in tabs.visited"
        :key="tab.path"
        :label="tab.title"
        :name="tab.path"
        :closable="tab.path !== '/dashboard'"
      />
    </el-tabs>
    <el-dropdown trigger="click" @command="onCommand">
      <el-button text class="more-btn" aria-label="标签页操作">
        <el-icon><MoreFilled /></el-icon>
      </el-button>
      <template #dropdown>
        <el-dropdown-menu>
          <el-dropdown-item command="refresh">刷新当前页</el-dropdown-item>
          <el-dropdown-item command="closeOthers">关闭其他</el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>
  </div>
</template>

<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import type { TabsPaneContext } from 'element-plus'
import { useTabsStore } from '@/stores/tabs'

const tabs = useTabsStore()
const route = useRoute()
const router = useRouter()

function onClick(pane: TabsPaneContext) {
  const path = String(pane.paneName || '')
  if (path && path !== route.path) router.push(path)
}

function onRemove(path: string | number) {
  const target = String(path)
  const next = tabs.remove(target)
  if (route.path === target) router.push(next)
}

function onCommand(command: string) {
  if (command === 'refresh') {
    router.go(0)
  } else if (command === 'closeOthers') {
    tabs.closeOthers(route.path)
  }
}
</script>

<style scoped lang="scss">
.tabs-bar {
  display: flex;
  height: 42px;
  flex-shrink: 0;
  align-items: flex-end;
  gap: 6px;
  padding: 0 12px;
  background: var(--panel);
  border-bottom: 1px solid var(--border);
}

.tabs {
  flex: 1;
  min-width: 0;

  :deep(.el-tabs__header) {
    margin: 0;
    border-bottom: none;
  }

  :deep(.el-tabs__nav-wrap) {
    &::after {
      display: none;
    }
  }

  :deep(.el-tabs__item) {
    height: 32px;
    margin-right: 4px;
    border: 1px solid var(--border) !important;
    border-radius: 4px 4px 0 0;
    background: var(--app-bg);
    color: var(--text-2);
    font-size: 12px;
  }

  :deep(.el-tabs__item.is-active) {
    background: var(--panel);
    color: var(--primary);
    font-weight: 600;
  }
}

.more-btn {
  color: var(--text-2);
  margin-bottom: 4px;
}
</style>
