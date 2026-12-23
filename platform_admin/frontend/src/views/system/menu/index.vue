<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>菜单管理</h2>
        <p>目录、菜单与按钮权限的层级维护</p>
      </div>
      <el-button v-permission="'system:menu:add'" type="primary" :icon="Plus" @click="openCreate(null)">
        新增目录
      </el-button>
    </div>

    <div class="table-panel">
      <el-table
        :data="tree"
        v-loading="loading"
        row-key="id"
        default-expand-all
        :tree-props="{ children: 'children' }"
      >
        <el-table-column label="菜单名称" min-width="200">
          <template #default="{ row }">
            <span class="menu-name">
              <el-icon v-if="row.icon"><component :is="row.icon" /></el-icon>
              <span>{{ row.name }}</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="id" label="#" width="70" align="center" />
        <el-table-column label="类型" width="80">
          <template #default="{ row }">
            <el-tag :type="typeTag(row.type)" size="small" effect="plain">
              {{ typeLabel(row.type) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="path" label="路由地址" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.path || '-' }}</template>
        </el-table-column>
        <el-table-column prop="component" label="组件" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="mono muted">{{ row.component || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="permission" label="权限标识" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="mono">{{ row.permission || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="sort" label="排序" width="70" />
        <el-table-column label="可见" width="70">
          <template #default="{ row }">
            <el-tag :type="row.visible ? 'success' : 'info'" size="small">
              {{ row.visible ? '是' : '否' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="70">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'danger'" size="small">
              {{ row.status === 1 ? '正常' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="170" fixed="right" class-name="table-actions">
          <template #default="{ row }">
            <el-button
              v-if="row.type !== 'F'"
              v-permission="'system:menu:add'"
              text
              type="primary"
              @click="openCreate(row)"
            >
              新增
            </el-button>
            <el-button v-permission="'system:menu:edit'" text type="primary" @click="openEdit(row)">
              编辑
            </el-button>
            <el-button
              v-permission="'system:menu:delete'"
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
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑菜单' : '新增菜单'"
      width="620px"
      destroy-on-close
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="88px">
        <el-form-item label="菜单类型">
          <el-radio-group v-model="form.type">
            <el-radio-button value="M">目录</el-radio-button>
            <el-radio-button value="C">菜单</el-radio-button>
            <el-radio-button value="F">按钮</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="上级菜单">
          <el-tree-select
            v-model="form.parent_id"
            :data="parentTree"
            :props="{ label: 'name', value: 'id', children: 'children' }"
            check-strictly
            clearable
            placeholder="不选则为顶级"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="名称" prop="name">
          <el-input v-model="form.name" maxlength="50" />
        </el-form-item>
        <template v-if="form.type !== 'F'">
          <el-form-item label="路由地址" prop="path">
            <el-input v-model="form.path" placeholder="以 / 开头，如 /system/user" />
          </el-form-item>
          <el-form-item label="图标">
            <IconSelect v-model="form.icon" />
          </el-form-item>
        </template>
        <template v-if="form.type === 'C'">
          <el-form-item label="组件路径" prop="component">
            <el-input v-model="form.component" placeholder="如 system/user/index" />
          </el-form-item>
          <el-form-item label="重定向">
            <el-input v-model="form.redirect" placeholder="可选" />
          </el-form-item>
        </template>
        <el-form-item label="权限标识" prop="permission">
          <el-input v-model="form.permission" placeholder="如 system:user:list" />
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="form.sort" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item v-if="form.type !== 'F'" label="显示">
          <el-switch v-model="form.visible" />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="form.status">
            <el-radio :value="1">正常</el-radio>
            <el-radio :value="0">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <div class="form-tip">
          目录用于侧边栏分组；菜单需填写组件路径；按钮只作为权限标识，不生成路由。
        </div>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ElMessage,
  ElMessageBox,
  type FormInstance,
  type FormItemRule,
  type FormRules,
} from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import IconSelect from '@/components/IconSelect.vue'
import { createMenu, deleteMenu, getMenuTree, updateMenu } from '@/api/menu'
import type { MenuItem } from '@/api/types'

const loading = ref(false)
const submitting = ref(false)
const tree = ref<MenuItem[]>([])

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const formRef = ref<FormInstance>()
const form = reactive({
  parent_id: null as number | null,
  name: '',
  type: 'M' as 'M' | 'C' | 'F',
  path: '',
  component: '',
  redirect: '',
  icon: '',
  permission: '',
  sort: 0,
  visible: true,
  status: 1,
})

function conditionalRequired(
  applies: () => boolean,
  message: string,
): FormItemRule {
  return {
    validator: (_rule, value, callback) => {
      if (applies() && !String(value || '').trim()) {
        callback(new Error(message))
        return
      }
      callback()
    },
    trigger: 'blur',
  }
}

const rules: FormRules = {
  name: [{ required: true, message: '请输入名称', trigger: 'blur' }],
  path: [conditionalRequired(() => form.type === 'C', '菜单类型必须填写路由地址')],
  component: [conditionalRequired(() => form.type === 'C', '菜单类型必须填写组件路径')],
  permission: [conditionalRequired(() => form.type === 'F', '按钮类型必须填写权限标识')],
}

const parentTree = computed<MenuItem[]>(() => {
  const filter = (nodes: MenuItem[]): MenuItem[] => {
    const result: MenuItem[] = []
    for (const node of nodes) {
      if (node.type === 'F' || node.id === editingId.value) continue
      const children = node.children ? filter(node.children) : []
      result.push({ ...node, children: children.length ? children : undefined })
    }
    return result
  }
  return filter(tree.value)
})

function typeLabel(type: string) {
  return ({ M: '目录', C: '菜单', F: '按钮' } as Record<string, string>)[type] || type
}

function typeTag(type: string) {
  return ({ M: 'warning', C: 'primary', F: 'info' } as Record<string, 'warning' | 'primary' | 'info'>)[type] || 'info'
}

async function load() {
  loading.value = true
  try {
    tree.value = await getMenuTree(true)
  } finally {
    loading.value = false
  }
}

function resetForm() {
  Object.assign(form, {
    parent_id: null,
    name: '',
    type: 'M',
    path: '',
    component: '',
    redirect: '',
    icon: '',
    permission: '',
    sort: 0,
    visible: true,
    status: 1,
  })
}

function openCreate(parent: MenuItem | null) {
  editingId.value = null
  resetForm()
  if (parent) {
    form.parent_id = parent.id
    form.type = parent.type === 'M' ? 'C' : 'F'
  }
  dialogVisible.value = true
}

function openEdit(row: MenuItem) {
  editingId.value = row.id
  Object.assign(form, {
    parent_id: row.parent_id,
    name: row.name,
    type: row.type,
    path: row.path || '',
    component: row.component || '',
    redirect: row.redirect || '',
    icon: row.icon || '',
    permission: row.permission || '',
    sort: row.sort,
    visible: row.visible,
    status: row.status,
  })
  dialogVisible.value = true
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  submitting.value = true
  try {
    const payload = {
      parent_id: form.parent_id,
      name: form.name,
      type: form.type,
      path: form.type === 'F' ? null : form.path || null,
      component: form.type === 'C' ? form.component || null : null,
      redirect: form.type === 'C' ? form.redirect || null : null,
      icon: form.type === 'F' ? null : form.icon || null,
      permission: form.permission || null,
      sort: form.sort,
      visible: form.visible,
      status: form.status,
    }
    if (editingId.value) {
      await updateMenu(editingId.value, payload)
    } else {
      await createMenu(payload)
    }
    ElMessage.success('保存成功，重新登录后路由生效')
    dialogVisible.value = false
    await load()
  } finally {
    submitting.value = false
  }
}

async function remove(row: MenuItem) {
  try {
    await ElMessageBox.confirm(`确定删除菜单「${row.name}」吗？`, '删除确认', { type: 'warning' })
    await deleteMenu(row.id)
    ElMessage.success('删除成功')
    await load()
  } catch {
    // cancelled
  }
}

onMounted(() => void load())
</script>

<style scoped lang="scss">
.menu-name {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
</style>
