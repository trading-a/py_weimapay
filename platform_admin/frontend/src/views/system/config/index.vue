<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>参数设置</h2>
        <p>系统级键值参数，支持在线维护；业务开关从内置参数读取。</p>
      </div>
    </div>

    <div class="search-panel">
      <el-input
        v-model="filters.keyword"
        placeholder="名称 / 参数键"
        clearable
        style="width: 230px"
        @keyup.enter="search"
      />
      <el-input
        v-model="filters.config_group"
        placeholder="分组"
        clearable
        style="width: 150px"
        @keyup.enter="search"
      />
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
    </div>

    <div class="table-panel">
      <div class="toolbar">
        <span class="muted">共 {{ total }} 项参数</span>
        <el-button v-if="canAdd" type="primary" :icon="Plus" @click="openCreate">
          新增参数
        </el-button>
      </div>

      <el-table :data="rows" v-loading="loading" row-key="id">
        <el-table-column prop="id" label="#" width="64" align="center" />
        <el-table-column prop="name" label="名称" min-width="150" />
        <el-table-column label="参数键" min-width="250" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="config-key">{{ row.config_key }}</span>
            <el-tag v-if="row.is_builtin" size="small" type="warning" class="builtin-tag">
              内置
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="参数值" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            <template v-if="row.value_type === 'bool'">
              <el-tag
                v-if="normalizedBool(row.config_value) !== null"
                size="small"
                :type="normalizedBool(row.config_value) ? 'success' : 'info'"
              >
                {{ normalizedBool(row.config_value) ? '开启' : '关闭' }}
              </el-tag>
              <span v-else class="muted">—</span>
            </template>
            <template v-else>{{ row.config_value === null || row.config_value === '' ? '—' : row.config_value }}</template>
          </template>
        </el-table-column>
        <el-table-column prop="config_group" label="分组" width="110" />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.value_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">{{ row.remark || '—' }}</template>
        </el-table-column>
        <el-table-column label="更新时间" width="175">
          <template #default="{ row }">
            <span class="muted">{{ formatDateTime(row.updated_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column v-if="canEdit || canDelete" label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button v-if="canEdit" type="primary" link @click="openEdit(row)">编辑</el-button>
            <el-button
              v-if="canDelete"
              type="danger"
              link
              :disabled="row.is_builtin"
              :title="row.is_builtin ? '内置参数不能删除' : ''"
              @click="remove(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <Pagination
        v-model:page="page"
        v-model:page-size="pageSize"
        :total="total"
        @change="load"
      />
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑参数' : '新增参数'"
      width="560px"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <el-alert
        v-if="editingBuiltin"
        type="info"
        :closable="false"
        show-icon
        title="内置参数不可删除，也不能修改参数键或值类型；修改参数值会立即影响对应业务规则。"
        style="margin-bottom: 14px"
      />
      <el-form label-width="86px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" maxlength="100" placeholder="便于识别参数的名称" />
        </el-form-item>
        <el-form-item label="参数键" required>
          <el-input
            v-model="form.config_key"
            :disabled="editingBuiltin"
            maxlength="100"
            placeholder="如 merchant.registration.enabled"
          />
        </el-form-item>
        <el-form-item label="类型" required>
          <el-select
            v-model="form.value_type"
            :disabled="editingBuiltin"
            style="width: 100%"
            @change="onValueTypeChange"
          >
            <el-option v-for="type in valueTypes" :key="type" :label="type" :value="type" />
          </el-select>
        </el-form-item>
        <el-form-item label="参数值">
          <el-switch
            v-if="form.value_type === 'bool'"
            :model-value="formBoolValue"
            active-text="开启"
            inactive-text="关闭"
            @update:model-value="setFormBoolValue"
          />
          <el-input
            v-else-if="form.value_type === 'int'"
            v-model="form.config_value"
            placeholder="请输入整数"
          />
          <el-input
            v-else
            v-model="form.config_value"
            type="textarea"
            :rows="form.value_type === 'json' ? 5 : 3"
            :placeholder="form.value_type === 'json' ? '请输入合法 JSON' : '请输入参数值'"
          />
        </el-form-item>
        <el-form-item label="分组">
          <el-input v-model="form.config_group" maxlength="50" placeholder="default" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" maxlength="255" placeholder="说明用途和影响范围" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="submitting" @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import Pagination from '@/components/Pagination.vue'
import { createConfig, deleteConfig, listConfigs, updateConfig } from '@/api/config'
import type { ConfigItem } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { formatDateTime } from '@/utils/format'

const valueTypes = ['string', 'int', 'bool', 'json']
const auth = useAuthStore()
const canAdd = computed(() => auth.hasPerm('system:config:add'))
const canEdit = computed(() => auth.hasPerm('system:config:edit'))
const canDelete = computed(() => auth.hasPerm('system:config:delete'))

const loading = ref(false)
const submitting = ref(false)
const rows = ref<ConfigItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const filters = reactive({ keyword: '', config_group: '' })

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const editingBuiltin = ref(false)
const form = reactive({
  name: '',
  config_key: '',
  config_value: '',
  config_group: 'default',
  value_type: 'string',
  remark: '',
})

const formBoolValue = computed(() => normalizedBool(form.config_value) === true)

function normalizedBool(value: string | null | undefined): boolean | null {
  const normalized = String(value ?? '').trim().toLowerCase()
  if (normalized === 'true' || normalized === '1') return true
  if (normalized === 'false' || normalized === '0') return false
  return null
}

function setFormBoolValue(value: string | number | boolean) {
  form.config_value = value ? 'true' : 'false'
}

function onValueTypeChange(value: string) {
  if (value === 'bool') form.config_value = 'true'
  else if (value === 'int') form.config_value = ''
  else if (value === 'json') form.config_value = '{}'
}

async function load() {
  loading.value = true
  try {
    const data = await listConfigs({
      page: page.value,
      page_size: pageSize.value,
      keyword: filters.keyword.trim() || undefined,
      config_group: filters.config_group.trim() || undefined,
    })
    rows.value = data.items
    total.value = data.total
  } catch {
    // The request interceptor displays the error.
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  void load()
}

function resetFilters() {
  filters.keyword = ''
  filters.config_group = ''
  search()
}

function resetForm(data: Partial<typeof form> = {}) {
  Object.assign(form, {
    name: '',
    config_key: '',
    config_value: '',
    config_group: 'default',
    value_type: 'string',
    remark: '',
    ...data,
  })
}

function openCreate() {
  editingId.value = null
  editingBuiltin.value = false
  resetForm()
  dialogVisible.value = true
}

function openEdit(row: ConfigItem) {
  editingId.value = row.id
  editingBuiltin.value = row.is_builtin
  resetForm({
    name: row.name,
    config_key: row.config_key,
    config_value: row.config_value || '',
    config_group: row.config_group,
    value_type: row.value_type,
    remark: row.remark || '',
  })
  dialogVisible.value = true
}

function valueError(): string {
  if (form.value_type === 'bool') {
    return normalizedBool(form.config_value) === null ? '请选择布尔值' : ''
  }
  if (form.value_type === 'int' && !/^[+-]?\d+$/.test(form.config_value.trim())) {
    return '参数值必须是整数'
  }
  if (form.value_type === 'json') {
    try {
      JSON.parse(form.config_value)
    } catch {
      return '参数值必须是合法 JSON'
    }
  }
  return ''
}

async function submit() {
  if (!form.name.trim()) {
    ElMessage.warning('请输入参数名称')
    return
  }
  if (!/^[a-z][a-z0-9_.:-]{1,99}$/.test(form.config_key.trim())) {
    ElMessage.warning('参数键需以小写字母开头，仅包含小写字母、数字、_.:-')
    return
  }
  const problem = valueError()
  if (problem) {
    ElMessage.warning(problem)
    return
  }
  submitting.value = true
  try {
    const value =
      form.value_type === 'bool'
        ? normalizedBool(form.config_value)
          ? 'true'
          : 'false'
        : form.config_value
    const payload = {
      name: form.name.trim(),
      config_key: form.config_key.trim(),
      config_value: value,
      config_group: form.config_group.trim() || 'default',
      value_type: form.value_type,
      remark: form.remark.trim() || null,
    }
    if (editingId.value) await updateConfig(editingId.value, payload)
    else await createConfig(payload)
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await load()
  } catch {
    // Keep the dialog open for retry; the request interceptor displays the error.
  } finally {
    submitting.value = false
  }
}

async function remove(row: ConfigItem) {
  try {
    await ElMessageBox.confirm(`确定删除参数「${row.name}」（${row.config_key}）吗？`, '删除确认', {
      type: 'warning',
    })
    await deleteConfig(row.id)
    ElMessage.success('删除成功')
    if (rows.value.length === 1 && page.value > 1) page.value -= 1
    await load()
  } catch {
    // Cancelled or the request interceptor already displayed the error.
  }
}

onMounted(() => void load())
</script>

<style scoped>
.config-key {
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
  font-size: 12px;
  font-weight: 600;
}
.builtin-tag {
  margin-left: 6px;
}
</style>
