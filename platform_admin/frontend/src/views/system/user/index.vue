<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>用户管理</h2>
        <p>维护平台员工账号与角色</p>
      </div>
    </div>

    <div class="user-layout">
      <div class="content-col">
        <div class="search-panel">
          <el-input v-model="filters.username" placeholder="用户名" clearable style="width: 160px" />
          <el-input v-model="filters.nickname" placeholder="昵称" clearable style="width: 160px" />
          <el-input v-model="filters.phone" placeholder="手机号" clearable style="width: 150px" />
          <el-select v-model="filters.status" placeholder="状态" clearable style="width: 110px">
            <el-option label="正常" :value="1" />
            <el-option label="停用" :value="0" />
          </el-select>
          <el-button type="primary" @click="search">查询</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </div>

        <div class="table-panel">
          <div class="toolbar">
            <div class="toolbar-left">
              <span class="muted">共 {{ total }} 个平台员工</span>
            </div>
            <div class="toolbar-right">
              <el-button v-permission="'system:user:add'" type="primary" :icon="Plus" @click="openCreate">
                新增用户
              </el-button>
            </div>
          </div>

          <el-table :data="rows" v-loading="loading" row-key="id">
            <el-table-column prop="id" label="#" width="70" align="center" />
            <el-table-column prop="username" label="用户名" min-width="100" />
            <el-table-column prop="nickname" label="昵称" min-width="95" />
            <el-table-column label="角色" min-width="130">
              <template #default="{ row }">
                <el-tag v-for="name in row.role_names" :key="name" size="small" class="role-tag">
                  {{ name }}
                </el-tag>
                <span v-if="!row.role_names.length" class="muted">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="phone" label="手机号" min-width="110">
              <template #default="{ row }">{{ row.phone || '-' }}</template>
            </el-table-column>
            <el-table-column label="状态" width="80">
              <template #default="{ row }">
                <el-switch
                  v-model="row.status"
                  :active-value="1"
                  :inactive-value="0"
                  :disabled="
                    row.is_superadmin ||
                    row.id === auth.user?.id ||
                    !auth.hasPerm('system:user:changeStatus') ||
                    statusPending.has(row.id)
                  "
                  @change="(value: number) => onStatusChange(row, value)"
                />
              </template>
            </el-table-column>
            <el-table-column label="操作" width="190" fixed="right" class-name="table-actions">
              <template #default="{ row }">
                <el-button v-permission="'system:user:edit'" text type="primary" @click="openEdit(row)">
                  编辑
                </el-button>
                <el-button
                  v-permission="'system:user:assignRole'"
                  text
                  type="primary"
                  @click="openAssignRole(row)"
                >
                  角色
                </el-button>
                <el-dropdown
                  v-if="auth.hasPerm(['system:user:resetPwd', 'system:user:delete'])"
                  trigger="click"
                  @command="(cmd: string) => onRowCommand(cmd, row)"
                >
                  <el-button text type="primary">
                    更多<el-icon><ArrowDown /></el-icon>
                  </el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item v-if="auth.hasPerm('system:user:resetPwd')" command="reset">
                        重置密码
                      </el-dropdown-item>
                      <el-dropdown-item
                        v-if="auth.hasPerm('system:user:delete')"
                        command="delete"
                        divided
                      >
                        <span class="danger-text">删除用户</span>
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </template>
            </el-table-column>
          </el-table>

          <Pagination v-model:page="page" v-model:page-size="pageSize" :total="total" @change="load" />
        </div>
      </div>
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑用户' : '新增用户'"
      width="640px"
      destroy-on-close
    >
      <el-form ref="formRef" :model="form" :rules="formRules" label-width="82px">
        <el-form-item label="用户名" prop="username">
          <el-input
            v-model="form.username"
            :disabled="Boolean(editingId)"
            placeholder="字母开头，字母/数字/下划线/短横线"
          />
        </el-form-item>
        <el-form-item v-if="!editingId" label="初始密码" prop="password">
          <el-input v-model="form.password" type="password" show-password placeholder="12-72 位" />
        </el-form-item>
        <el-form-item label="昵称" prop="nickname">
          <el-input v-model="form.nickname" maxlength="50" />
        </el-form-item>
        <el-form-item v-if="auth.hasPerm('system:user:assignRole')" label="角色">
          <el-select v-model="form.role_ids" multiple placeholder="选择角色" style="width: 100%">
            <el-option
              v-for="role in roleOptions"
              :key="role.id"
              :label="role.name"
              :value="role.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="form.email" placeholder="name@example.com" />
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="form.phone" maxlength="20" />
        </el-form-item>
        <el-form-item label="性别">
          <el-radio-group v-model="form.gender">
            <el-radio :value="0">未知</el-radio>
            <el-radio :value="1">男</el-radio>
            <el-radio :value="2">女</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="form.status">
            <el-radio :value="1">正常</el-radio>
            <el-radio :value="0">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="255" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="roleDialogVisible" title="分配角色" width="460px">
      <div class="form-tip">为目标用户选择一个或多个角色。</div>
      <el-select v-model="selectedRoleIds" multiple style="width: 100%; margin-top: 12px">
        <el-option v-for="role in roleOptions" :key="role.id" :label="role.name" :value="role.id" />
      </el-select>
      <template #footer>
        <el-button @click="roleDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveRoles">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { ArrowDown, Plus } from '@element-plus/icons-vue'
import Pagination from '@/components/Pagination.vue'
import { roleOptions as fetchRoleOptions } from '@/api/role'
import {
  createUser,
  deleteUser,
  listUsers,
  resetUserPassword,
  setUserRoles,
  setUserStatus,
  updateUser,
} from '@/api/user'
import type { OptionItem, UserItem } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { optionalEmailRule } from '@/utils/validation'

const auth = useAuthStore()

const loading = ref(false)
const submitting = ref(false)
const rows = ref<UserItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const roleOptions = ref<OptionItem[]>([])
const originalRoleIds = ref<number[]>([])
const statusPending = ref(new Set<number>())
let loadSequence = 0

const filters = reactive({
  username: '',
  nickname: '',
  phone: '',
  status: '' as number | '',
})

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const formRef = ref<FormInstance>()
const form = reactive({
  username: '',
  password: '',
  nickname: '',
  email: '',
  phone: '',
  gender: 0,
  status: 1,
  remark: '',
  role_ids: [] as number[],
})

const formRules: FormRules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 2, max: 50, message: '长度为 2-50 位', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入初始密码', trigger: 'blur' },
    { min: 12, max: 72, message: '密码长度为 12-72 位', trigger: 'blur' },
  ],
  nickname: [{ required: true, message: '请输入昵称', trigger: 'blur' }],
  email: [optionalEmailRule()],
}

const roleDialogVisible = ref(false)
const selectedRoleIds = ref<number[]>([])
const roleTargetId = ref<number | null>(null)

async function load() {
  const sequence = ++loadSequence
  loading.value = true
  try {
    const data = await listUsers({
      page: page.value,
      page_size: pageSize.value,
      username: filters.username || undefined,
      nickname: filters.nickname || undefined,
      phone: filters.phone || undefined,
      status: filters.status === '' ? undefined : filters.status,
    })
    if (sequence !== loadSequence) return
    rows.value = data.items
    total.value = data.total
  } catch {
    // The response interceptor presents the request error.
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

function search() {
  page.value = 1
  void load()
}

function resetFilters() {
  filters.username = ''
  filters.nickname = ''
  filters.phone = ''
  filters.status = ''
}

function resetForm() {
  form.username = ''
  form.password = ''
  form.nickname = ''
  form.email = ''
  form.phone = ''
  form.gender = 0
  form.status = 1
  form.remark = ''
  form.role_ids = []
  originalRoleIds.value = []
}

function openCreate() {
  editingId.value = null
  resetForm()
  dialogVisible.value = true
}

function openEdit(row: UserItem) {
  editingId.value = row.id
  form.username = row.username
  form.password = ''
  form.nickname = row.nickname
  form.email = row.email || ''
  form.phone = row.phone || ''
  form.gender = row.gender
  form.status = row.status
  form.remark = row.remark || ''
  form.role_ids = [...row.role_ids]
  originalRoleIds.value = [...row.role_ids]
  dialogVisible.value = true
}

async function submit() {
  if (submitting.value || !formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  submitting.value = true
  let profileUpdated = false
  try {
    if (editingId.value) {
      const userId = editingId.value
      await updateUser(userId, {
        nickname: form.nickname,
        email: form.email || null,
        phone: form.phone || null,
        gender: form.gender,
        status: form.status,
        remark: form.remark || null,
      })
      profileUpdated = true
      const rolesChanged =
        [...form.role_ids].sort().join(',') !== [...originalRoleIds.value].sort().join(',')
      if (auth.hasPerm('system:user:assignRole') && rolesChanged) {
        await setUserRoles(userId, form.role_ids)
      }
    } else {
      await createUser({
        username: form.username,
        password: form.password,
        nickname: form.nickname,
        email: form.email || null,
        phone: form.phone || null,
        gender: form.gender,
        status: form.status,
        remark: form.remark || null,
        role_ids: auth.hasPerm('system:user:assignRole') ? form.role_ids : [],
      })
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await load()
  } catch {
    if (profileUpdated) {
      ElMessage.warning('用户资料已保存，但角色未保存，请重试')
      await load()
    }
  } finally {
    submitting.value = false
  }
}

async function onStatusChange(row: UserItem, value: number) {
  if (statusPending.value.has(row.id)) return
  statusPending.value = new Set(statusPending.value).add(row.id)
  try {
    await setUserStatus(row.id, value)
    ElMessage.success(value === 1 ? '已启用' : '已停用')
  } catch {
    row.status = value === 1 ? 0 : 1
  } finally {
    const pending = new Set(statusPending.value)
    pending.delete(row.id)
    statusPending.value = pending
  }
}

function openAssignRole(row: UserItem) {
  roleTargetId.value = row.id
  selectedRoleIds.value = [...row.role_ids]
  roleDialogVisible.value = true
}

async function saveRoles() {
  if (!roleTargetId.value || submitting.value) return
  submitting.value = true
  try {
    await setUserRoles(roleTargetId.value, selectedRoleIds.value)
    ElMessage.success('角色已更新')
    roleDialogVisible.value = false
    await load()
  } catch {
    // Keep the dialog open for retry; the interceptor displays the error.
  } finally {
    submitting.value = false
  }
}

async function onRowCommand(command: string, row: UserItem) {
  if (command === 'reset') {
    try {
      const result = await ElMessageBox.prompt('请输入新密码（12-72 位）', '重置密码', {
        inputType: 'password',
        inputValidator: (value) => {
          if (!value) return '密码不能为空'
          if (value.length < 12 || value.length > 72) return '密码长度为 12-72 位'
          return true
        },
      })
      await resetUserPassword(row.id, result.value)
      ElMessage.success('密码已重置')
    } catch {
      // cancelled
    }
    return
  }

  if (command === 'delete') {
    try {
      await ElMessageBox.confirm(`确定删除用户「${row.username}」吗？`, '删除确认', {
        type: 'warning',
      })
      await deleteUser(row.id)
      ElMessage.success('删除成功')
      await load()
    } catch {
      // cancelled
    }
  }
}

onMounted(async () => {
  try {
    const roles = await (auth.hasPerm('system:user:assignRole')
      ? fetchRoleOptions()
      : Promise.resolve([]))
    roleOptions.value = roles
    await load()
  } catch {
    // The response interceptor presents initialization errors.
  }
})
</script>

<style scoped lang="scss">
.user-layout {
  display: block;
}

.content-col {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.role-tag {
  margin: 2px 4px 2px 0;
}

</style>
