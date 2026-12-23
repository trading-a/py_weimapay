<template>
  <el-select v-model="model" filterable clearable placeholder="选择图标" class="icon-select">
    <el-option v-for="name in icons" :key="name" :label="name" :value="name">
      <span class="icon-option">
        <el-icon><component :is="name" /></el-icon>
        <span>{{ name }}</span>
      </span>
    </el-option>
  </el-select>
</template>

<script setup lang="ts">
const model = defineModel<string | null>({ default: null })

const icons = [
  'Odometer', 'Setting', 'User', 'UserFilled', 'Menu', 'OfficeBuilding', 'Collection',
  'Tools', 'Monitor', 'Document', 'Key', 'Connection', 'HomeFilled', 'Grid', 'DataBoard',
  'DataAnalysis', 'Files', 'Folder', 'Lock', 'Bell', 'Star', 'List', 'Tickets',
  'Management', 'Operation', 'Postcard', 'Message', 'Calendar', 'Clock', 'Coin',
  'PieChart', 'TrendCharts', 'Histogram', 'ShoppingCart', 'Goods', 'Van', 'Location',
  'Guide', 'Promotion', 'SwitchButton', 'Platform', 'Cpu', 'Cloudy', 'Sunny',
]
</script>

<style scoped>
.icon-select {
  width: 100%;
}

.icon-option {
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
