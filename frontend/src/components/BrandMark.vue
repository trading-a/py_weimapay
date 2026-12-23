<script setup lang="ts">
withDefaults(defineProps<{ light?: boolean }>(), { light: false })
</script>

<template>
  <span class="brand-mark" :class="{ light }" aria-hidden="true">
    <svg viewBox="0 0 32 32" fill="none">
      <path d="M5 11.5C5 9.57 6.57 8 8.5 8h15C25.43 8 27 9.57 27 11.5v9c0 1.93-1.57 3.5-3.5 3.5h-15A3.5 3.5 0 0 1 5 20.5v-9Z" stroke="currentColor" stroke-width="1.8"/>
      <path d="M9 13.5h14M9 17h5M18 17h5M9 20h3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>
      <circle cx="23" cy="20" r="1.3" fill="currentColor"/>
    </svg>
  </span>
</template>

<style scoped>
.brand-mark { display:inline-grid; place-items:center; width:34px; height:34px; color:#f7f4ea; background:var(--green-900); border-radius:11px; }
.brand-mark svg { width:25px; height:25px; }
.brand-mark.light { background:#f7f4ea; color:var(--green-900); }
</style>

