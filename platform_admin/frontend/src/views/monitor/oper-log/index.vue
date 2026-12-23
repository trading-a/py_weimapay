<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>操作日志</h2>
        <p>记录所有写操作的审计信息（参数已脱敏）</p>
      </div>
    </div>

    <div class="search-panel">
      <el-input v-model="filters.username" placeholder="操作人" clearable style="width: 150px" />
      <el-input v-model="filters.module" placeholder="模块，如 用户管理" clearable style="width: 180px" />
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
            v-permission="'monitor:operlog:delete'"
            :disabled="!selection.length"
            @click="removeSelected"
          >
            删除选中
          </el-button>
          <el-button v-permission="'monitor:operlog:delete'" type="danger" plain @click="clearAll">
            清空日志
          </el-button>
        </div>
      </div>

      <el-table :data="rows" v-loading="loading" row-key="id" @selection-change="onSelection">
        <el-table-column type="selection" width="46" />
        <el-table-column prop="id" label="#" width="70" align="center" />
        <el-table-column prop="module" label="模块" min-width="100" />
        <el-table-column prop="action" label="操作" min-width="120" />
        <el-table-column prop="username" label="操作人" min-width="100">
          <template #default="{ row }">{{ row.username || '-' }}</template>
        </el-table-column>
        <el-table-column prop="method" label="方法" width="80" />
        <el-table-column prop="path" label="路径" min-width="200" show-overflow-tooltip>
          <template #default="{ row }"><span class="mono">{{ row.path }}</span></template>
        </el-table-column>
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'danger'" size="small">
              {{ row.status === 1 ? '成功' : '失败' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="duration_ms" label="耗时" width="90">
          <template #default="{ row }">{{ row.duration_ms }} ms</template>
        </el-table-column>
        <el-table-column prop="ip" label="IP" min-width="120">
          <template #default="{ row }">{{ row.ip || '-' }}</template>
        </el-table-column>
        <el-table-column label="时间" min-width="160">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="76" fixed="right" class-name="table-actions">
          <template #default="{ row }">
            <el-button text type="primary" @click="openDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>

      <Pagination v-model:page="page" v-model:page-size="pageSize" :total="total" @change="load" />
    </div>

    <el-drawer v-model="detailVisible" title="操作日志详情" size="560px">
      <el-descriptions v-if="detail" :column="1" border>
        <el-descriptions-item label="模块">{{ detail.module }}</el-descriptions-item>
        <el-descriptions-item label="操作">{{ detail.action }}</el-descriptions-item>
        <el-descriptions-item label="操作人">{{ detail.username || '-' }}</el-descriptions-item>
        <el-descriptions-item label="方法">{{ detail.method }}</el-descriptions-item>
        <el-descriptions-item label="路径">{{ detail.path }}</el-descriptions-item>
        <el-descriptions-item label="权限码">{{ detail.perm_code || '-' }}</el-descriptions-item>
        <el-descriptions-item label="IP">{{ detail.ip || '-' }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag :type="detail.status === 1 ? 'success' : 'danger'" size="small">
            {{ detail.status === 1 ? '成功' : '失败' }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="耗时">{{ detail.duration_ms }} ms</el-descriptions-item>
        <el-descriptions-item label="时间">{{ formatDateTime(detail.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="User-Agent">{{ detail.user_agent || '-' }}</el-descriptions-item>
        <el-descriptions-item label="请求参数">
          <pre class="log-block">{{ prettyParams(detail.request_params) }}</pre>
        </el-descriptions-item>
        <el-descriptions-item v-if="detail.error_msg" label="错误信息">
          <pre class="log-block error">{{ detail.error_msg }}</pre>
        </el-descriptions-item>
      </el-descriptions>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import Pagination from '@/components/Pagination.vue'
import { deleteOperationLogs, listOperationLogs } from '@/api/log'
import type { OperationLogItem } from '@/api/types'
import { formatDateTime } from '@/utils/format'

const loading = ref(false)
const rows = ref<OperationLogItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const dateRange = ref<[string, string] | null>(null)
const selection = ref<OperationLogItem[]>([])

const filters = reactive({ username: '', module: '', status: '' as number | '' })

function endOfDay(value: string | undefined): string | undefined {
  return value ? `${value.slice(0, 10)} 23:59:59` : undefined
}

const detailVisible = ref(false)
const detail = ref<OperationLogItem | null>(null)

async function load() {
  loading.value = true
  try {
    const data = await listOperationLogs({
      page: page.value,
      page_size: pageSize.value,
      username: filters.username || undefined,
      module: filters.module || undefined,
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
  filters.module = ''
  filters.status = ''
  dateRange.value = null
  search()
}

function onSelection(selectionRows: OperationLogItem[]) {
  selection.value = selectionRows
}

function openDetail(row: OperationLogItem) {
  detail.value = row
  detailVisible.value = true
}

function prettyParams(params: string | null): string {
  if (!params) return '-'
  try {
    return JSON.stringify(JSON.parse(params), null, 2)
  } catch {
    return params
  }
}

async function removeSelected() {
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selection.value.length} 条日志吗？`, '删除确认', {
      type: 'warning',
    })
    await deleteOperationLogs(selection.value.map((item) => item.id))
    ElMessage.success('删除成功')
    await load()
  } catch {
    // cancelled
  }
}

async function clearAll() {
  try {
    await ElMessageBox.confirm('确定清空全部操作日志吗？此操作不可恢复。', '清空确认', {
      type: 'warning',
    })
    await deleteOperationLogs(undefined, true)
    ElMessage.success('已清空')
    await load()
  } catch {
    // cancelled
  }
}

onMounted(() => void load())
</script>

<style scoped>
.log-block {
  margin: 0;
  max-height: 260px;
  overflow: auto;
  padding: 10px;
  border-radius: 4px;
  background: var(--panel-2);
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-all;
}
.log-block.error {
  color: #dc2626;
}
</style>
