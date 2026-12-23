<template>
  <main class="app-main">
    <router-view v-slot="{ Component }">
      <component :is="Component" :key="route.fullPath" />
    </router-view>
  </main>
</template>

<script setup lang="ts">
import { useRoute } from 'vue-router'

const route = useRoute()
</script>

<style scoped lang="scss">
.app-main {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 18px;
}
</style>
