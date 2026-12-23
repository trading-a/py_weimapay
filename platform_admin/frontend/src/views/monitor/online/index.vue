<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>在线用户</h2>
        <p>最近 30 分钟内有活动的登录会话</p>
      </div>
      <el-button :icon="Refresh" plain :loading="loading" @click="load">刷新</el-button>
    </div>

    <div class="search-panel">
      <el-input v-model="filters.username" placeholder="用户名" clearable style="width: 180px" />
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
      <span class="muted">当前在线 {{ total }} 个会话</span>
    </div>

    <div class="table-panel">
      <el-table :data="rows" v-loading="loading" row-key="sid">
        <el-table-column prop="username" label="用户名" min-width="120" />
        <el-table-column prop="nickname" label="昵称" min-width="120" />
        <el-table-column prop="ip" label="IP" min-width="130">
          <template #default="{ row }">{{ row.ip || '-' }}</template>
        </el-table-column>
        <el-table-column prop="user_agent" label="浏览器" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">{{ row.user_agent || '-' }}</template>
        </el-table-column>
        <el-table-column label="登录时间" min-width="170">
          <template #default="{ row }">{{ formatDateTime(row.login_at) }}</template>
        </el-table-column>
        <el-table-column label="最后活动" min-width="170">
          <template #default="{ row }">{{ formatDateTime(row.last_active_at) }}</template>
        </el-table-column>
        <el-table-column label="会话到期" min-width="170">
          <template #default="{ row }">{{ formatDateTime(row.expires_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="100" fixed="right" class-name="table-actions">
          <template #default="{ row }">
            <el-button
              v-permission="'monitor:online:forceLogout'"
              text
              type="danger"
              :disabled="row.sid === currentSid"
              @click="kick(row)"
            >
              强制下线
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <Pagination v-model:page="page" v-model:page-size="pageSize" :total="total" @change="load" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import Pagination from '@/components/Pagination.vue'
import { forceLogout, listOnlineUsers } from '@/api/log'
import type { OnlineUserItem } from '@/api/types'
import { formatDateTime } from '@/utils/format'
import { getAccessTokenSid } from '@/utils/auth'

const loading = ref(false)
const rows = ref<OnlineUserItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const filters = reactive({ username: '' })
const currentSid = getAccessTokenSid()

async function load() {
  loading.value = true
  try {
    const data = await listOnlineUsers({
      page: page.value,
      page_size: pageSize.value,
      username: filters.username || undefined,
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
  search()
}

async function kick(row: OnlineUserItem) {
  try {
    await ElMessageBox.confirm(
      `确定强制用户「${row.username}」下线吗？该会话将立即失效。`,
      '强制下线',
      { type: 'warning' },
    )
    await forceLogout(row.sid)
    ElMessage.success('已强制下线')
    await load()
  } catch {
    // cancelled
  }
}

onMounted(() => void load())
</script>
