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
    <button
      v-if="scope.selectedPublicId"
      type="button"
      class="app-scope-clear"
      @click="scope.clear()"
    >全部</button>
  </div>
</template>

<style scoped>
.app-scope-picker { display:flex; align-items:center; gap:8px; margin-left:12px; padding:5px 8px 5px 11px; border:1px solid #deddd3; border-radius:10px; background:#fbfaf4; }
.app-scope-picker.scoped { border-color:#bed0c0; background:#eef5ed; }
.app-scope-label { color:#76837a; font-size:10px; font-weight:650; white-space:nowrap; }
.app-scope-select { width:170px; }
.app-scope-select :deep(.el-select__wrapper) { min-height:26px; padding:0 24px 0 8px; background:transparent; box-shadow:none !important; font-size:12px; font-weight:600; }
.app-scope-select :deep(.el-select__placeholder) { color:#244c3c; }
.app-scope-clear { border:0; background:transparent; color:#6d8172; cursor:pointer; font-size:10px; padding:2px 3px; }
.app-scope-clear:hover { color:#1d5f46; }
@media(max-width:1100px) { .app-scope-picker { margin-left:0; } }
@media(max-width:720px) { .app-scope-label { display:none; } .app-scope-select { width:135px; } }
</style>
