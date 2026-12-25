<script setup lang="ts">
const page = defineModel<number>('page', { default: 1 })
const pageSize = defineModel<number>('pageSize', { default: 20 })

defineProps<{ total: number }>()
const emit = defineEmits<{ change: [] }>()

function onSizeChange() {
  page.value = 1
  emit('change')
}
</script>

<template>
  <div class="console-pagination">
    <el-pagination
      v-model:current-page="page"
      v-model:page-size="pageSize"
      :page-sizes="[10, 20, 50, 100]"
      :total="total"
      :pager-count="5"
      :hide-on-single-page="false"
      background
      layout="total, sizes, prev, pager, next, jumper"
      @current-change="emit('change')"
      @size-change="onSizeChange"
    />
  </div>
</template>
