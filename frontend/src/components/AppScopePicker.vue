<script setup lang="ts">
import { onMounted } from 'vue'
import { useAppScopeStore } from '../stores/appScope'

const scope = useAppScopeStore()

function change(value: string) {
  scope.select(value || null)
}

onMounted(() => { scope.ensureLoaded() })
</script>

<template>
  <div class="app-scope-picker" :class="{ scoped: Boolean(scope.selectedPublicId) }">
    <span class="app-scope-label">应用视角</span>
    <el-select
      :model-value="scope.selectedPublicId || ''"
      :loading="!scope.ready"
      size="small"
      class="app-scope-select"
      popper-class="console-popper"
      aria-label="应用视角"
      placeholder="全部应用"
      @change="change"
    >
      <el-option label="全部应用" value="" />
      <el-option
        v-for="app in scope.apps"
        :key="app.public_id"
        :label="app.status === 'disabled' ? `${app.name}（已停用）` : app.name"
        :value="app.public_id"
      />
    </el-select>
    <el-button
      v-if="scope.selectedPublicId"
      link
      type="primary"
      size="small"
      class="app-scope-clear"
      @click="scope.clear()"
    >全部应用</el-button>
  </div>
</template>

<style scoped>
.app-scope-picker {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  padding: 4px 8px 4px 10px;
  border: 1px solid var(--console-border, #e2e8f0);
  border-radius: 4px;
  background: var(--console-panel-2, #f8fafc);
}
.app-scope-picker.scoped {
  border-color: #bfd2fa;
  background: #eff6ff;
}
.app-scope-label {
  color: var(--console-text-3, #64748b);
  font-size: 12px;
  white-space: nowrap;
}
.app-scope-select {
  width: 170px;
}
.app-scope-select :deep(.el-select__wrapper) {
  min-height: 26px;
  padding: 0 24px 0 4px;
  background: transparent;
  box-shadow: none !important;
  font-size: 12px;
  font-weight: 600;
}
.app-scope-clear {
  padding: 0;
  font-size: 11px;
}
@media (max-width: 1100px) {
  .app-scope-label { display: none; }
  .app-scope-select { width: 140px; }
}
@media (max-width: 720px) {
  .app-scope-picker { padding-left: 6px; }
  .app-scope-select { width: 116px; }
  .app-scope-clear { display: none; }
}
</style>
