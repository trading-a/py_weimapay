<template>
  <div class="app-shell">
    <Sidebar />
    <div class="app-body">
      <Navbar />
      <TabsView />
      <AppMain />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import Sidebar from './components/Sidebar.vue'
import Navbar from './components/Navbar.vue'
import TabsView from './components/TabsView.vue'
import AppMain from './components/AppMain.vue'
import { useAppStore } from '@/stores/app'
import { useTabsStore } from '@/stores/tabs'

const route = useRoute()
const app = useAppStore()
const tabs = useTabsStore()

onMounted(() => app.applyTheme())

watch(
  () => route.fullPath,
  () => {
    if (route.meta.title) tabs.add(route)
  },
  { immediate: true },
)
</script>

<style scoped lang="scss">
.app-shell {
  display: flex;
  height: 100vh;
  overflow: hidden;
  background: var(--app-bg);
}

.app-body {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
}
</style>
