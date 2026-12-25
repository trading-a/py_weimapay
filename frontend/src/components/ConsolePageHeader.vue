<script setup lang="ts">
defineProps<{
  title?: string
  description?: string
}>()
</script>

<template>
  <header class="console-page-header">
    <div class="console-page-header__content">
      <h2><slot name="title">{{ title }}</slot></h2>
      <p v-if="description || $slots.description">
        <slot name="description">{{ description }}</slot>
      </p>
    </div>
    <div v-if="$slots.actions" class="console-page-header__actions">
      <slot name="actions" />
    </div>
  </header>
</template>
