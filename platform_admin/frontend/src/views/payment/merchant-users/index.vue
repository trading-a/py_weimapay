<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>商户用户</h2>
        <p>查看商户所有者和成员账号，必要时停用或恢复其商户门户登录。</p>
      </div>
    </div>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="这里管理商户门户的登录账号；成员关系和角色由商户所有者维护。停用后该用户无法登录、现有会话立即失效，但不会删除成员关系。"
      style="margin-bottom: 14px"
    />
    <div class="search-panel">
      <el-input
        v-model="filters.q"
        clearable
        placeholder="邮箱 / 姓名 / 商户名称"
        style="width: 240px"
        @keyup.enter="search"
      />
      <el-select v-model="filters.status" clearable placeholder="全部状态" style="width: 130px">
        <el-option label="正常" value="active" />
        <el-option label="已停用" value="disabled" />
      </el-select>
      <el-select v-model="filters.role" clearable placeholder="全部角色" style="width: 140px">
        <el-option label="所有者" value="owner" />
        <el-option label="财务" value="finance" />
        <el-option label="开发者" value="developer" />
        <el-option label="只读成员" value="viewer" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="reset">重置</el-button>
    </div>
    <div class="table-panel">
      <div class="toolbar"><span class="muted">共 {{ total }} 个商户用户</span></div>
      <el-table :data="rows" v-loading="loading" empty-text="没有符合条件的商户用户">
        <el-table-column label="用户" min-width="210">
          <template #default="{ row }">
            <b>{{ row.display_name }}</b>
            <div class="sub">{{ row.email }}</div>
          </template>
        </el-table-column>
        <el-table-column label="所属商户 / 角色" min-width="280">
          <template #default="{ row }">
            <div v-for="membership in row.memberships" :key="membership.id" class="membership">
              <span class="merchant-name">{{ membership.merchant_name }}</span>
              <el-tag size="small" effect="plain">{{ membership.role_label }}</el-tag>
              <el-tag
                v-if="membership.merchant_status === 'suspended'"
                size="small"
                type="danger"
                effect="plain"
              >商户已暂停</el-tag>
              <el-tag
                v-else-if="membership.merchant_status === 'pending'"
                size="small"
                type="warning"
                effect="plain"
              >商户待审核</el-tag>
            </div>
            <span v-if="!row.memberships.length" class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="账号状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'active' ? 'success' : 'danger'">
              {{ row.status === 'active' ? '正常' : '已停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最近登录" width="170">
          <template #default="{ row }">{{ dateTime(row.last_login_at) }}</template>
        </el-table-column>
        <el-table-column label="注册时间" width="170">
          <template #default="{ row }">{{ dateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openDetail(row)">查看</el-button>
            <el-button
              v-if="row.status === 'active' && canManage"
              type="danger"
              link
              @click="openStatus(row, 'disabled')"
            >停用</el-button>
            <el-button
              v-else-if="canManage"
              type="primary"
              link
              @click="openStatus(row, 'active')"
            >启用</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="prev, pager, next"
        style="margin-top: 14px; justify-content: flex-end"
        @current-change="load"
      />
    </div>

    <el-drawer v-model="drawer.visible" title="商户用户详情" size="480px">
      <template v-if="drawer.row">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="姓名">{{ drawer.row.display_name }}</el-descriptions-item>
          <el-descriptions-item label="邮箱">{{ drawer.row.email }}</el-descriptions-item>
          <el-descriptions-item label="账号状态">
            <el-tag :type="drawer.row.status === 'active' ? 'success' : 'danger'">
              {{ drawer.row.status === 'active' ? '正常' : '已停用' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="注册时间">{{ dateTime(drawer.row.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="最近登录">{{ dateTime(drawer.row.last_login_at) }}</el-descriptions-item>
        </el-descriptions>
        <h4 class="drawer-title">所属商户（{{ drawer.row.membership_count }}）</h4>
        <el-table :data="drawer.row.memberships" size="small" border>
          <el-table-column label="商户" min-width="160">
            <template #default="{ row: membership }">
              <b>{{ membership.merchant_name }}</b>
              <div class="sub">{{ membership.merchant_public_id }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="role_label" label="角色" width="90" />
          <el-table-column label="商户状态" width="100">
            <template #default="{ row: membership }">
              {{ merchantStatus[membership.merchant_status] || membership.merchant_status }}
            </template>
          </el-table-column>
        </el-table>
        <div v-if="canManage" class="drawer-actions">
          <el-button
            v-if="drawer.row.status === 'active'"
            type="danger"
            @click="openStatus(drawer.row, 'disabled')"
          >停用账号</el-button>
          <el-button v-else type="primary" @click="openStatus(drawer.row, 'active')">启用账号</el-button>
        </div>
      </template>
    </el-drawer>

    <el-dialog
      v-model="dialog.visible"
      :title="dialog.status === 'disabled' ? '停用商户用户' : '启用商户用户'"
      width="460px"
    >
      <el-alert
        v-if="dialog.status === 'disabled'"
        type="warning"
        :closable="false"
        title="停用后该用户无法登录商户门户，现有登录会话立即失效；不会删除商户成员关系。"
      />
      <el-alert
        v-else
        type="info"
        :closable="false"
        title="启用后该用户可重新登录商户门户，原有成员关系仍然有效。"
      />
      <p class="dialog-target">{{ dialog.target?.display_name }}（{{ dialog.target?.email }}）</p>
      <el-form label-position="top" style="margin-top: 12px">
        <el-form-item :label="dialog.status === 'disabled' ? '停用原因 *' : '启用说明'">
          <el-input
            v-model="dialog.reason"
            type="textarea"
            :rows="3"
            maxlength="500"
            :placeholder="dialog.status === 'disabled' ? '请填写停用原因' : '可选'"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog.visible = false">取消</el-button>
        <el-button
          :type="dialog.status === 'disabled' ? 'danger' : 'primary'"
          :loading="dialog.saving"
          @click="submitStatus"
        >确认{{ dialog.status === 'disabled' ? '停用' : '启用' }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { dateTime, merchantStatus } from '@/utils/payment'

const auth = useAuthStore()
const rows = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const filters = reactive({ q: '', status: '', role: '' })
const canManage = computed(() => auth.hasPerm('payment:merchant_user:manage'))
const drawer = reactive<{ visible: boolean; row: any | null }>({ visible: false, row: null })
const dialog = reactive<any>({
  visible: false,
  status: 'disabled',
  target: null,
  reason: '',
  saving: false,
})

async function load() {
  loading.value = true
  try {
    const res = await http.get<any>('/payment-admin/merchant-users', {
      params: {
        page: page.value,
        page_size: pageSize,
        q: filters.q || undefined,
        status: filters.status || undefined,
        role: filters.role || undefined,
      },
    })
    rows.value = res.items
    total.value = res.total
    if (drawer.visible && drawer.row) {
      const latest = rows.value.find((item: any) => item.id === drawer.row.id)
      if (latest) drawer.row = latest
    }
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

function reset() {
  filters.q = ''
  filters.status = ''
  filters.role = ''
  search()
}

function openDetail(row: any) {
  drawer.row = row
  drawer.visible = true
}

function openStatus(row: any, status: 'active' | 'disabled') {
  Object.assign(dialog, {
    visible: true,
    status,
    target: row,
    reason: '',
    saving: false,
  })
}

async function submitStatus() {
  if (dialog.status === 'disabled' && !dialog.reason.trim()) {
    ElMessage.warning('请填写停用原因')
    return
  }
  dialog.saving = true
  try {
    const updated = await http.patch<any>(
      `/payment-admin/merchant-users/${dialog.target.id}/status`,
      { status: dialog.status, reason: dialog.reason },
    )
    ElMessage.success(dialog.status === 'disabled' ? '商户用户已停用' : '商户用户已启用')
    dialog.visible = false
    if (drawer.row?.id === updated.id) drawer.row = updated
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    dialog.saving = false
  }
}

onMounted(load)
</script>

<style scoped>
.sub {
  font-size: 11px;
  color: #939c96;
  margin-top: 3px;
}
.membership {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  line-height: 22px;
}
.membership + .membership {
  margin-top: 4px;
}
.merchant-name {
  font-weight: 500;
}
.drawer-title {
  margin: 20px 0 10px;
  font-size: 14px;
}
.drawer-actions {
  margin-top: 18px;
}
.dialog-target {
  margin: 14px 0 0;
  font-weight: 500;
}
</style>
