<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import ConsolePagination from '../../components/ConsolePagination.vue'
import { useClientPagination } from '../../composables/useClientPagination'
import { useAuthStore } from '../../stores/auth'
import { dt } from '../../utils/format'

const auth = useAuthStore()
const allItems = ref<any[]>([])
const loading = ref(true)
const loaded = ref(false)
const loadFailed = ref(false)
const invite = reactive({ email: '', role: 'viewer' })
const inviteOpen = ref(false)
const inviting = ref(false)
const changingId = ref<number | null>(null)
const merchantId = computed(() => auth.merchant?.id)
const canManage = computed(() => auth.can('merchant:members:manage'))
const roleLabels: Record<string, string> = { owner: '所有者', finance: '财务', developer: '开发者', viewer: '只读成员' }
const { page, pageSize, total, items: pagedItems, resetPage } = useClientPagination(allItems)
let requestSeq = 0

async function load() {
  if (!merchantId.value) {
    loading.value = false
    loaded.value = true
    return
  }
  const seq = ++requestSeq
  loading.value = true
  loadFailed.value = false
  try {
    const res = await http.get(`/console/merchants/${merchantId.value}/members`) as any
    if (seq !== requestSeq) return
    allItems.value = res.items || []
    loaded.value = true
  } catch (e) {
    if (seq !== requestSeq) return
    if (!loaded.value) loadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function openInvite() {
  invite.email = ''
  invite.role = 'viewer'
  inviteOpen.value = true
}

async function sendInvite() {
  if (!invite.email.trim()) {
    ElMessage.warning('请输入已注册用户的邮箱')
    return
  }
  inviting.value = true
  try {
    await http.post(`/console/merchants/${merchantId.value}/members`, invite)
    ElMessage.success('成员已添加')
    inviteOpen.value = false
    invite.email = ''
    resetPage()
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    inviting.value = false
  }
}

async function changeRole(member: any, role: string) {
  changingId.value = member.id
  try {
    await http.patch(`/console/merchants/${merchantId.value}/members/${member.id}`, { role })
    ElMessage.success('成员角色已更新')
    await load()
    await auth.fetchMe()
  } catch (e) {
    ElMessage.error((e as Error).message)
    await load()
  } finally {
    changingId.value = null
  }
}

onMounted(() => { void load() })
</script>

<template>
  <div class="console-page">
    <ConsolePageHeader
      title="成员管理"
      description="同一商户下的成员按角色获得权限。开发者管理接入，财务处理退款，所有者负责成员和商户设置。"
    >
      <template #actions>
        <el-button v-if="canManage" type="primary" @click="openInvite">＋ 添加成员</el-button>
      </template>
    </ConsolePageHeader>

    <el-alert
      class="console-alert"
      type="info"
      :closable="false"
      show-icon
      title="添加成员前，对方需要先注册账号并记住注册邮箱。成员只会访问当前商户，角色决定能查看和管理哪些功能；商户必须至少保留一个所有者。"
    />

    <section class="console-table-panel">
      <div class="console-table-toolbar">
        <div class="console-table-toolbar__left">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载成员列表…' : `${auth.merchant?.name} 的成员，共 ${total} 位` }}</span>
        </div>
        <div class="console-table-toolbar__right">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载…' : `当前显示 ${pagedItems.length} 位` }}</span>
        </div>
      </div>
      <el-table v-loading="loading" element-loading-text="正在加载成员列表…" :data="pagedItems" row-key="id">
        <el-table-column label="成员" min-width="190">
          <template #default="{ row }">
            <div class="member-cell">
              <span class="member-avatar">{{ (row.display_name || '成').slice(0, 1) }}</span>
              <b>{{ row.display_name }}<small v-if="row.user_id === auth.me?.user.id">（你）</small></b>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="邮箱" min-width="220">
          <template #default="{ row }"><span class="console-muted">{{ row.email }}</span></template>
        </el-table-column>
        <el-table-column label="角色" width="170">
          <template #default="{ row }">
            <el-select
              v-if="canManage"
              :model-value="row.role"
              size="small"
              style="width: 132px"
              :loading="changingId === row.id"
              :disabled="changingId === row.id"
              @change="(role: string) => changeRole(row, role)"
            >
              <el-option v-for="(label, key) in roleLabels" :key="key" :label="label" :value="key" />
            </el-select>
            <el-tag v-else type="info" size="small">{{ roleLabels[row.role] || row.role }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="加入时间" width="170">
          <template #default="{ row }"><span class="console-muted">{{ dt(row.created_at) }}</span></template>
        </el-table-column>
        <template #empty>
          <div v-if="loading" class="console-empty console-empty--small"></div>
          <div v-else-if="loadFailed" class="console-empty">
            <strong>成员列表加载失败</strong>
            <span>请检查网络或稍后重试。</span>
            <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
          </div>
          <div v-else class="console-empty">
            <strong>暂无成员</strong>
            <span>添加已注册的成员后，会显示在这里。</span>
          </div>
        </template>
      </el-table>
      <ConsolePagination v-if="loaded && !loadFailed" v-model:page="page" v-model:page-size="pageSize" :total="total" />
    </section>

    <el-dialog
      v-model="inviteOpen"
      title="添加商户成员"
      width="440px"
      class="console-dialog"
      :close-on-click-modal="false"
    >
      <div class="console-form-grid" style="grid-template-columns: minmax(0, 1fr)">
        <div class="console-form-item">
          <label>注册邮箱 *</label>
          <el-input v-model="invite.email" type="email" placeholder="请输入已注册用户的邮箱" />
          <div class="console-hint">对方必须先自行注册账号；系统不会通过邮件发送默认密码。</div>
        </div>
        <div class="console-form-item">
          <label>角色</label>
          <el-select v-model="invite.role" style="width: 100%">
            <el-option v-for="(label, key) in roleLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </div>
      </div>
      <template #footer>
        <el-button @click="inviteOpen = false">取消</el-button>
        <el-button type="primary" :loading="inviting" @click="sendInvite">添加成员</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.member-cell { display: flex; align-items: center; gap: 10px; }
.member-avatar { display: grid; width: 30px; height: 30px; flex: 0 0 auto; place-items: center; color: #1d4ed8; font-size: 12px; font-weight: 700; background: #dbeafe; border-radius: 4px; }
.member-cell b { font-size: 13px; font-weight: 600; }
.member-cell small { margin-left: 3px; color: var(--console-text-3); font-weight: 400; }
</style>
