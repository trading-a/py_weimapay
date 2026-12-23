<template>
  <el-sub-menu v-if="item.children && item.children.length" :index="item.path || `dir-${item.id}`">
    <template #title>
      <el-icon v-if="item.icon"><component :is="item.icon" /></el-icon>
      <span>{{ item.name }}</span>
    </template>
    <SidebarItem v-for="child in item.children" :key="child.id" :item="child" />
  </el-sub-menu>
  <el-menu-item v-else-if="item.path" :index="item.path">
    <el-icon v-if="item.icon"><component :is="item.icon" /></el-icon>
    <template #title>{{ item.name }}</template>
  </el-menu-item>
</template>

<script setup lang="ts">
import type { RouteItem } from '@/api/types'

defineOptions({ name: 'SidebarItem' })
defineProps<{ item: RouteItem }>()
</script>
