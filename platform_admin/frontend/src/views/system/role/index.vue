<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>角色管理</h2>
        <p>角色信息与菜单授权</p>
      </div>
    </div>

    <div class="search-panel">
      <el-input v-model="filters.name" placeholder="角色名称" clearable style="width: 170px" />
      <el-input v-model="filters.code" placeholder="角色编码" clearable style="width: 170px" />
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
          <span class="muted">共 {{ total }} 个角色</span>
        </div>
        <div class="toolbar-right">
          <el-button v-permission="'system:role:add'" type="primary" :icon="Plus" @click="openCreate">
            新增角色
          </el-button>
        </div>
      </div>

      <el-table :data="rows" v-loading="loading" row-key="id">
        <el-table-column prop="id" label="#" width="70" align="center" />
        <el-table-column prop="name" label="角色名称" min-width="130" />
        <el-table-column prop="code" label="角色编码" min-width="140">
          <template #default="{ row }">
            <span class="mono">{{ row.code }}</span>
            <el-tag v-if="row.is_builtin" size="small" type="warning" class="builtin-tag">内置</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="user_count" label="用户数" width="90" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'danger'" size="small">
              {{ row.status === 1 ? '正常' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.remark || '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="250" fixed="right" class-name="table-actions">
          <template #default="{ row }">
            <el-button v-permission="'system:role:edit'" text type="primary" @click="openEdit(row)">
              编辑
            </el-button>
            <el-button
              v-permission="'system:role:assignMenu'"
              text
              type="primary"
              @click="openMenus(row)"
            >
              菜单
            </el-button>
            <el-button
              v-permission="'system:role:delete'"
              text
              type="danger"
              :disabled="row.is_builtin"
              @click="remove(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <Pagination v-model:page="page" v-model:page-size="pageSize" :total="total" @change="load" />
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑角色' : '新增角色'"
      width="520px"
      destroy-on-close
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="86px">
        <el-form-item label="角色名称" prop="name">
          <el-input v-model="form.name" maxlength="50" />
        </el-form-item>
        <el-form-item label="角色编码" prop="code">
          <el-input
            v-model="form.code"
            :disabled="Boolean(editingId && editingBuiltin)"
            placeholder="小写字母开头，如 payment_ops"
          />
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="form.sort" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="form.status">
            <el-radio :value="1">正常</el-radio>
            <el-radio :value="0">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="3" maxlength="255" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="menuDialogVisible" title="分配菜单权限" width="620px" destroy-on-close>
      <div class="form-tip">
        勾选角色可访问的菜单与按钮。父级目录会自动出现在侧边栏中。
      </div>
      <div v-loading="menuInitializing" class="tree-box">
        <el-tree
          ref="menuTreeRef"
          :data="menuTree"
          node-key="id"
          show-checkbox
          check-strictly
          default-expand-all
          :props="{ label: 'name', children: 'children' }"
        >
          <template #default="{ data }">
            <span class="tree-node">
              <span>{{ data.name }}</span>
              <el-tag v-if="data.type === 'F'" size="small" type="info" effect="plain">按钮</el-tag>
              <span v-if="data.permission" class="perm muted mono">{{ data.permission }}</span>
            </span>
          </template>
        </el-tree>
      </div>
      <template #footer>
        <el-button @click="menuDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="submitting"
          :disabled="menuInitializing"
          @click="saveMenus"
        >保存权限</el-button>
      </template>
    </el-dialog>

  </div>
</template>

<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import Pagination from '@/components/Pagination.vue'
import { getMenuTree } from '@/api/menu'
import {
  createRole,
  deleteRole,
  getRoleMenus,
  listRoles,
  setRoleMenus,
  updateRole,
} from '@/api/role'
import type { MenuItem, RoleItem } from '@/api/types'

const loading = ref(false)
const submitting = ref(false)
const rows = ref<RoleItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)

const filters = reactive({ name: '', code: '', status: '' as number | '' })

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const editingBuiltin = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({
  name: '',
  code: '',
  sort: 0,
  status: 1,
  remark: '',
})

const rules: FormRules = {
  name: [{ required: true, message: '请输入角色名称', trigger: 'blur' }],
  code: [
    { required: true, message: '请输入角色编码', trigger: 'blur' },
    { pattern: /^[a-z][a-z0-9_:-]{1,49}$/, message: '小写字母开头，可含数字、_、:、-', trigger: 'blur' },
  ],
}

const menuDialogVisible = ref(false)
const menuRole = ref<RoleItem | null>(null)
const menuTree = ref<MenuItem[]>([])
const menuTreeRef = ref<any>()
const menuInitializing = ref(false)
let menuOpenSequence = 0

let loadSequence = 0

async function load() {
  const sequence = ++loadSequence
  loading.value = true
  try {
    const data = await listRoles({
      page: page.value,
      page_size: pageSize.value,
      name: filters.name || undefined,
      code: filters.code || undefined,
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
  filters.name = ''
  filters.code = ''
  filters.status = ''
  search()
}

function openCreate() {
  editingId.value = null
  editingBuiltin.value = false
  Object.assign(form, {
    name: '',
    code: '',
    sort: 0,
    status: 1,
    remark: '',
  })
  dialogVisible.value = true
}

function openEdit(row: RoleItem) {
  editingId.value = row.id
  editingBuiltin.value = row.is_builtin
  Object.assign(form, {
    name: row.name,
    code: row.code,
    sort: row.sort,
    status: row.status,
    remark: row.remark || '',
  })
  dialogVisible.value = true
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  submitting.value = true
  try {
    if (editingId.value) {
      await updateRole(editingId.value, { ...form })
    } else {
      await createRole({ ...form })
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await load()
  } finally {
    submitting.value = false
  }
}

async function remove(row: RoleItem) {
  try {
    await ElMessageBox.confirm(`确定删除角色「${row.name}」吗？`, '删除确认', { type: 'warning' })
    await deleteRole(row.id)
    ElMessage.success('删除成功')
    await load()
  } catch {
    // cancelled
  }
}

async function openMenus(row: RoleItem) {
  const sequence = ++menuOpenSequence
  menuRole.value = row
  menuTree.value = []
  menuInitializing.value = true
  menuDialogVisible.value = true
  try {
    const [tree, ids] = await Promise.all([getMenuTree(true), getRoleMenus(row.id)])
    if (
      sequence !== menuOpenSequence ||
      !menuDialogVisible.value ||
      menuRole.value?.id !== row.id
    ) return
    menuTree.value = tree
    await nextTick()
    menuTreeRef.value?.setCheckedKeys(ids)
  } catch {
    if (sequence === menuOpenSequence) menuDialogVisible.value = false
  } finally {
    if (sequence === menuOpenSequence) menuInitializing.value = false
  }
}

async function saveMenus() {
  if (!menuRole.value || menuInitializing.value || submitting.value) return
  const roleId = menuRole.value.id
  const ids = (menuTreeRef.value?.getCheckedKeys() || []) as number[]
  submitting.value = true
  try {
    await setRoleMenus(roleId, ids)
    ElMessage.success('菜单权限已更新，相关用户重新登录后生效')
    menuDialogVisible.value = false
  } catch {
    // Keep the dialog open so the user can retry after a failed request.
  } finally {
    submitting.value = false
  }
}

onMounted(() => void load())
</script>

<style scoped lang="scss">
.builtin-tag {
  margin-left: 6px;
}

.tree-box {
  margin-top: 12px;
  max-height: 380px;
  overflow: auto;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--panel-2);
}

.tree-node {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}

.perm {
  overflow: hidden;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
