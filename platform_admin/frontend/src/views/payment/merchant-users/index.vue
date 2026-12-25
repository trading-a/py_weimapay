<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>商户用户</h2>
        <p>查看商户所有者和成员账号，必要时管理密码或停用、恢复其商户门户登录。</p>
      </div>
    </div>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="这里管理商户门户的登录账号；成员关系和角色由商户所有者维护。停用后该用户无法登录、现有会话立即失效；修改或重置密码会更新该账号在所有所属商户的登录密码，并立即退出其全部商户门户会话。两者都不会删除成员关系，也不会修改平台员工账号。"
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
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button type="primary" link @click="openDetail(row)">查看</el-button>
              <el-dropdown
                v-if="canManagePassword"
                trigger="click"
                @command="(command: string) => onPasswordCommand(command, row)"
              >
                <el-button type="primary" link class="password-trigger">
                  密码<el-icon class="password-caret"><ArrowDown /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="change">修改密码</el-dropdown-item>
                    <el-dropdown-item command="reset">重置密码</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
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
            </div>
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
        <div v-if="canManagePassword || canManage" class="drawer-actions">
          <template v-if="canManagePassword">
            <el-button type="primary" plain @click="openPasswordChange(drawer.row)">修改密码</el-button>
            <el-button type="warning" plain @click="openPasswordReset(drawer.row)">重置密码</el-button>
          </template>
          <el-button
            v-if="canManage && drawer.row.status === 'active'"
            type="danger"
            @click="openStatus(drawer.row, 'disabled')"
          >停用账号</el-button>
          <el-button
            v-else-if="canManage"
            type="primary"
            @click="openStatus(drawer.row, 'active')"
          >启用账号</el-button>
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

    <el-dialog
      v-model="changeDialog.visible"
      title="修改商户用户密码"
      width="500px"
      :close-on-click-modal="false"
      :close-on-press-escape="!changeDialog.saving"
      :show-close="!changeDialog.saving"
      destroy-on-close
      @closed="clearChangeDialog"
    >
      <template v-if="changeDialog.target">
        <el-alert
          type="warning"
          :closable="false"
          show-icon
          title="修改后旧密码立即失效，该账号在所有所属商户的现有登录会话都会退出。无需填写原密码；不会改变成员关系、角色或账号状态。"
        />
        <p class="dialog-target">
          {{ changeDialog.target.display_name }}（{{ changeDialog.target.email }}）
        </p>
        <p v-if="changeDialog.target.status === 'disabled'" class="dialog-note">
          该账号当前已停用；密码更新后仍需先启用账号才能登录。
        </p>
        <el-form label-position="top" style="margin-top: 12px" @submit.prevent="submitPasswordChange">
          <el-form-item label="新密码 *">
            <el-input
              v-model="changeDialog.password"
              type="password"
              show-password
              autocomplete="new-password"
              maxlength="72"
              placeholder="8–72 个字符，同时包含字母和数字"
            />
          </el-form-item>
          <el-form-item label="确认新密码 *">
            <el-input
              v-model="changeDialog.confirmPassword"
              type="password"
              show-password
              autocomplete="new-password"
              maxlength="72"
              placeholder="再次输入新密码"
            />
          </el-form-item>
          <el-form-item label="操作备注">
            <el-input
              v-model="changeDialog.reason"
              type="textarea"
              :rows="2"
              maxlength="500"
              show-word-limit
              placeholder="可选，例如工单编号或修改原因"
            />
          </el-form-item>
        </el-form>
      </template>
      <template #footer>
        <el-button :disabled="changeDialog.saving" @click="changeDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="changeDialog.saving" @click="submitPasswordChange">
          确认修改
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="resetDialog.visible"
      :title="resetDialog.generatedPassword ? '密码已重置' : '重置商户用户密码'"
      width="520px"
      :close-on-click-modal="false"
      :close-on-press-escape="!resetDialog.saving"
      :show-close="!resetDialog.saving"
      destroy-on-close
      @closed="clearResetDialog"
    >
      <template v-if="resetDialog.target">
        <p class="dialog-target">
          {{ resetDialog.target.display_name }}（{{ resetDialog.target.email }}）
        </p>
        <p v-if="resetDialog.target.status === 'disabled'" class="dialog-note">
          该账号当前已停用；密码更新后仍需先启用账号才能登录。
        </p>
        <template v-if="!resetDialog.generatedPassword">
          <el-alert
            type="warning"
            :closable="false"
            show-icon
            title="系统将生成一个新的随机密码。旧密码立即失效，该账号在所有所属商户的现有登录会话都会退出。新密码只在本次结果中显示一次，关闭后无法再次查看。"
            style="margin-top: 12px"
          />
          <el-form label-position="top" style="margin-top: 12px" @submit.prevent="submitPasswordReset">
            <el-form-item label="操作备注">
              <el-input
                v-model="resetDialog.reason"
                type="textarea"
                :rows="2"
                maxlength="500"
                show-word-limit
                placeholder="可选，例如工单编号或重置原因"
              />
            </el-form-item>
          </el-form>
        </template>
        <template v-else>
          <el-alert
            type="success"
            :closable="false"
            show-icon
            title="新密码已生效。请现在复制并安全转交商户；关闭后无法再次查看，只能重新重置。"
            style="margin-top: 12px; margin-bottom: 12px"
          />
          <el-input
            :model-value="resetDialog.generatedPassword"
            readonly
            autocomplete="off"
            spellcheck="false"
            class="generated-password"
          >
            <template #append>
              <el-button @click="copyGeneratedPassword">复制密码</el-button>
            </template>
          </el-input>
          <p class="password-tip">
            该账号的全部商户门户会话已退出<span v-if="resetDialog.revokedSessions > 0">（{{ resetDialog.revokedSessions }} 个）</span>。
            不要通过聊天群、工单正文或截图转交明文密码。
          </p>
        </template>
      </template>
      <template #footer>
        <template v-if="!resetDialog.generatedPassword">
          <el-button :disabled="resetDialog.saving" @click="resetDialog.visible = false">取消</el-button>
          <el-button type="warning" :loading="resetDialog.saving" @click="submitPasswordReset">
            确认重置
          </el-button>
        </template>
        <el-button v-else type="primary" @click="resetDialog.visible = false">
          我已保存，关闭
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowDown } from '@element-plus/icons-vue'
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
const canManagePassword = computed(() => auth.hasPerm('payment:merchant_user:password'))
const drawer = reactive<{ visible: boolean; row: any | null }>({ visible: false, row: null })
const dialog = reactive<any>({
  visible: false,
  status: 'disabled',
  target: null,
  reason: '',
  saving: false,
})
const changeDialog = reactive<{
  visible: boolean
  target: any | null
  password: string
  confirmPassword: string
  reason: string
  saving: boolean
}>({
  visible: false,
  target: null,
  password: '',
  confirmPassword: '',
  reason: '',
  saving: false,
})
const resetDialog = reactive<{
  visible: boolean
  target: any | null
  reason: string
  saving: boolean
  generatedPassword: string
  revokedSessions: number
}>({
  visible: false,
  target: null,
  reason: '',
  saving: false,
  generatedPassword: '',
  revokedSessions: 0,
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

function onPasswordCommand(command: string, row: any) {
  if (command === 'change') openPasswordChange(row)
  else if (command === 'reset') openPasswordReset(row)
}

function openPasswordChange(row: any) {
  if (!canManagePassword.value) return
  Object.assign(changeDialog, {
    visible: true,
    target: row,
    password: '',
    confirmPassword: '',
    reason: '',
    saving: false,
  })
}

function clearChangeDialog() {
  Object.assign(changeDialog, {
    target: null,
    password: '',
    confirmPassword: '',
    reason: '',
    saving: false,
  })
}

function passwordValidationMessage(value: string): string {
  if (!value) return '请输入新密码'
  if (value.length < 8 || value.length > 72) return '密码长度需要在 8 到 72 个字符之间'
  if (new TextEncoder().encode(value).length > 72) {
    return '密码过长：UTF-8 编码后不能超过 72 个字节'
  }
  if (!/\p{L}/u.test(value) || !/\p{Nd}/u.test(value)) {
    return '密码需要同时包含字母和数字'
  }
  return ''
}

async function submitPasswordChange() {
  if (changeDialog.saving || !changeDialog.target) return
  const problem = passwordValidationMessage(changeDialog.password)
  if (problem) {
    ElMessage.warning(problem)
    return
  }
  if (changeDialog.password !== changeDialog.confirmPassword) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  changeDialog.saving = true
  try {
    const res = await http.put<{ revoked_sessions: number }>(
      `/payment-admin/merchant-users/${changeDialog.target.id}/password`,
      {
        password: changeDialog.password,
        reason: changeDialog.reason.trim() || undefined,
      },
    )
    ElMessage.success(
      res.revoked_sessions > 0
        ? `密码已修改，已退出该用户 ${res.revoked_sessions} 个会话`
        : '密码已修改',
    )
    changeDialog.password = ''
    changeDialog.confirmPassword = ''
    changeDialog.reason = ''
    changeDialog.visible = false
    await load()
  } catch {
    // Keep the dialog open for retry; the request interceptor displays the error.
  } finally {
    changeDialog.saving = false
  }
}

function openPasswordReset(row: any) {
  if (!canManagePassword.value) return
  Object.assign(resetDialog, {
    visible: true,
    target: row,
    reason: '',
    saving: false,
    generatedPassword: '',
    revokedSessions: 0,
  })
}

function clearResetDialog() {
  Object.assign(resetDialog, {
    target: null,
    reason: '',
    saving: false,
    generatedPassword: '',
    revokedSessions: 0,
  })
}

async function submitPasswordReset() {
  if (resetDialog.saving || !resetDialog.target) return
  resetDialog.saving = true
  try {
    const res = await http.post<{ password: string; revoked_sessions: number }>(
      `/payment-admin/merchant-users/${resetDialog.target.id}/password/reset`,
      { reason: resetDialog.reason.trim() || undefined },
    )
    resetDialog.generatedPassword = res.password
    resetDialog.revokedSessions = res.revoked_sessions
    resetDialog.reason = ''
    await load()
  } catch {
    // Keep the confirmation open for retry; the request interceptor displays the error.
  } finally {
    resetDialog.saving = false
  }
}

async function copyGeneratedPassword() {
  const value = resetDialog.generatedPassword
  if (!value) return
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value)
      ElMessage.success('密码已复制')
      return
    }
  } catch {
    // Insecure origins may expose the API but block writes; use the local fallback below.
  }
  const area = document.createElement('textarea')
  area.value = value
  area.setAttribute('readonly', '')
  area.style.position = 'fixed'
  area.style.left = '-9999px'
  area.style.opacity = '0'
  document.body.appendChild(area)
  area.focus()
  area.select()
  let copied = false
  try {
    copied = document.execCommand('copy')
  } catch {
    copied = false
  }
  document.body.removeChild(area)
  if (copied) ElMessage.success('密码已复制')
  else ElMessage.warning('复制失败，请手动选择密码复制')
}

onMounted(load)
</script>

<style scoped>
.row-actions {
  display: flex;
  align-items: center;
  gap: 16px;
  height: 24px;
  white-space: nowrap;
}
.row-actions :deep(.el-button) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 24px;
  margin-left: 0;
  padding: 0;
  line-height: 24px;
}
.row-actions :deep(.el-dropdown) {
  display: inline-flex;
  align-items: center;
  height: 24px;
  line-height: 24px;
}
.password-caret {
  margin-left: 3px;
  font-size: 11px;
}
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
.dialog-note {
  margin: 8px 0 0;
  color: #a15c00;
  font-size: 13px;
  line-height: 1.6;
}
.generated-password :deep(.el-input__inner) {
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
  font-size: 15px;
  letter-spacing: 0.04em;
}
.password-tip {
  margin: 10px 0 0;
  color: #737b76;
  font-size: 12px;
  line-height: 1.7;
}
</style>
