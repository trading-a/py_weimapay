<script setup lang="ts">
import { onMounted } from 'vue'
import { useAuthStore } from './stores/auth'

const auth = useAuthStore()
onMounted(() => {
  if (!auth.loaded) auth.fetchMe()
})
</script>

<template>
  <router-view />
</template>

