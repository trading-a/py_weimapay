<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>登录日志</h2>
        <p>登录成功与失败记录</p>
      </div>
    </div>

    <div class="search-panel">
      <el-input v-model="filters.username" placeholder="用户名" clearable style="width: 160px" />
      <el-select v-model="filters.status" placeholder="状态" clearable style="width: 110px">
        <el-option label="成功" :value="1" />
        <el-option label="失败" :value="0" />
      </el-select>
      <el-date-picker
        v-model="dateRange"
        type="daterange"
        range-separator="至"
        start-placeholder="开始时间"
        end-placeholder="结束时间"
        value-format="YYYY-MM-DD HH:mm:ss"
        style="width: 320px"
      />
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
    </div>

    <div class="table-panel">
      <div class="toolbar">
        <div class="toolbar-left">
          <span class="muted">共 {{ total }} 条记录</span>
        </div>
        <div class="toolbar-right">
          <el-button
            v-permission="'monitor:loginlog:delete'"
            :disabled="!selection.length"
            @click="removeSelected"
          >
            删除选中
          </el-button>
          <el-button v-permission="'monitor:loginlog:delete'" type="danger" plain @click="clearAll">
            清空日志
          </el-button>
        </div>
      </div>

      <el-table :data="rows" v-loading="loading" row-key="id" @selection-change="onSelection">
        <el-table-column type="selection" width="46" />
        <el-table-column prop="id" label="#" width="70" align="center" />
        <el-table-column prop="username" label="用户名" min-width="130" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'danger'" size="small">
              {{ row.status === 1 ? '成功' : '失败' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="message" label="说明" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.message || '-' }}</template>
        </el-table-column>
        <el-table-column prop="ip" label="IP" min-width="130">
          <template #default="{ row }">{{ row.ip || '-' }}</template>
        </el-table-column>
        <el-table-column prop="user_agent" label="浏览器" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">{{ row.user_agent || '-' }}</template>
        </el-table-column>
        <el-table-column label="登录时间" min-width="170">
          <template #default="{ row }">{{ formatDateTime(row.login_at) }}</template>
        </el-table-column>
      </el-table>

      <Pagination v-model:page="page" v-model:page-size="pageSize" :total="total" @change="load" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import Pagination from '@/components/Pagination.vue'
import { deleteLoginLogs, listLoginLogs } from '@/api/log'
import type { LoginLogItem } from '@/api/types'
import { formatDateTime } from '@/utils/format'

const loading = ref(false)
const rows = ref<LoginLogItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const dateRange = ref<[string, string] | null>(null)
const selection = ref<LoginLogItem[]>([])

const filters = reactive({ username: '', status: '' as number | '' })

function endOfDay(value: string | undefined): string | undefined {
  return value ? `${value.slice(0, 10)} 23:59:59` : undefined
}

async function load() {
  loading.value = true
  try {
    const data = await listLoginLogs({
      page: page.value,
      page_size: pageSize.value,
      username: filters.username || undefined,
      status: filters.status === '' ? undefined : filters.status,
      start_time: dateRange.value?.[0],
      end_time: endOfDay(dateRange.value?.[1]),
    })
    rows.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  void load()
}

function resetFilters() {
  filters.username = ''
  filters.status = ''
  dateRange.value = null
  search()
}

function onSelection(selectionRows: LoginLogItem[]) {
  selection.value = selectionRows
}

async function removeSelected() {
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selection.value.length} 条日志吗？`, '删除确认', {
      type: 'warning',
    })
    await deleteLoginLogs(selection.value.map((item) => item.id))
    ElMessage.success('删除成功')
    await load()
  } catch {
    // cancelled
  }
}

async function clearAll() {
  try {
    await ElMessageBox.confirm('确定清空全部登录日志吗？此操作不可恢复。', '清空确认', {
      type: 'warning',
    })
    await deleteLoginLogs(undefined, true)
    ElMessage.success('已清空')
    await load()
  } catch {
    // cancelled
  }
}

onMounted(() => void load())
</script>
