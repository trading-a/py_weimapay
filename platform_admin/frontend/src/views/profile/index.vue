<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2>个人中心</h2>
        <p>维护个人资料与登录密码</p>
      </div>
    </div>

    <div class="profile-grid">
      <section class="panel identity">
        <el-avatar :size="72" class="avatar">{{ initial }}</el-avatar>
        <h3>{{ auth.displayName }}</h3>
        <div class="username">@{{ auth.user?.username }}</div>
        <div class="meta">
          <div>
            <span>角色</span>
            <strong>
              <el-tag v-for="role in auth.roles" :key="role.id" size="small" class="role-tag">
                {{ role.name }}
              </el-tag>
              <span v-if="!auth.roles.length">-</span>
            </strong>
          </div>
        </div>
      </section>

      <section class="panel">
        <h3 class="section-title">基本资料</h3>
        <el-form :model="profileForm" label-width="80px" class="profile-form">
          <el-form-item label="昵称">
            <el-input v-model="profileForm.nickname" maxlength="50" />
          </el-form-item>
          <el-form-item label="邮箱">
            <el-input v-model="profileForm.email" placeholder="name@example.com" />
          </el-form-item>
          <el-form-item label="手机号">
            <el-input v-model="profileForm.phone" maxlength="20" />
          </el-form-item>
          <el-form-item label="性别">
            <el-radio-group v-model="profileForm.gender">
              <el-radio :value="0">未知</el-radio>
              <el-radio :value="1">男</el-radio>
              <el-radio :value="2">女</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="头像地址">
            <el-input v-model="profileForm.avatar" placeholder="https://..." />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="saving" @click="saveProfile">保存资料</el-button>
          </el-form-item>
        </el-form>
      </section>

      <section class="panel">
        <h3 class="section-title">修改密码</h3>
        <el-form ref="pwdFormRef" :model="pwdForm" :rules="pwdRules" label-width="80px" class="profile-form">
          <el-form-item label="原密码" prop="old_password">
            <el-input v-model="pwdForm.old_password" type="password" show-password />
          </el-form-item>
          <el-form-item label="新密码" prop="new_password">
            <el-input v-model="pwdForm.new_password" type="password" show-password />
          </el-form-item>
          <el-form-item label="确认密码" prop="confirm">
            <el-input v-model="pwdForm.confirm" type="password" show-password />
          </el-form-item>
          <el-form-item>
            <el-button type="danger" plain :loading="changing" @click="changePassword">
              修改密码并重新登录
            </el-button>
          </el-form-item>
        </el-form>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { changePassword as apiChangePassword, updateProfile } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'
import { usePermissionStore } from '@/stores/permission'
import { useTabsStore } from '@/stores/tabs'

const auth = useAuthStore()
const permission = usePermissionStore()
const tabs = useTabsStore()
const router = useRouter()

const saving = ref(false)
const changing = ref(false)
const pwdFormRef = ref<FormInstance>()

const profileForm = ref({
  nickname: '',
  email: '',
  phone: '',
  gender: 0,
  avatar: '',
})

const pwdForm = ref({ old_password: '', new_password: '', confirm: '' })

const pwdRules: FormRules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 12, max: 72, message: '密码长度为 12-72 位', trigger: 'blur' },
  ],
  confirm: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value, callback) => {
        if (value !== pwdForm.value.new_password) callback(new Error('两次输入的密码不一致'))
        else callback()
      },
      trigger: 'blur',
    },
  ],
}

const initial = computed(() => (auth.displayName || 'A').slice(0, 1).toUpperCase())

function fillForm() {
  const user = auth.user
  if (!user) return
  profileForm.value.nickname = user.nickname
  profileForm.value.email = user.email || ''
  profileForm.value.phone = user.phone || ''
  profileForm.value.gender = user.gender
  profileForm.value.avatar = user.avatar || ''
}

async function saveProfile() {
  saving.value = true
  try {
    await updateProfile({
      nickname: profileForm.value.nickname,
      email: profileForm.value.email || null,
      phone: profileForm.value.phone || null,
      gender: profileForm.value.gender,
      avatar: profileForm.value.avatar || null,
    })
    await auth.fetchMe()
    fillForm()
    ElMessage.success('资料已更新')
  } finally {
    saving.value = false
  }
}

async function changePassword() {
  if (!pwdFormRef.value) return
  const valid = await pwdFormRef.value.validate().catch(() => false)
  if (!valid) return
  changing.value = true
  try {
    await apiChangePassword({
      old_password: pwdForm.value.old_password,
      new_password: pwdForm.value.new_password,
    })
    ElMessage.success('密码已修改，请重新登录')
    permission.removeRoutes(router)
    tabs.reset()
    auth.reset()
    await router.push('/login')
  } catch {
    // The response interceptor presents validation and request errors.
  } finally {
    changing.value = false
  }
}

onMounted(async () => {
  await auth.fetchMe()
  fillForm()
})
</script>

<style scoped lang="scss">
.profile-grid {
  display: grid;
  grid-template-columns: 280px minmax(0, 1fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.identity {
  text-align: center;
  padding-top: 28px;
}

.avatar {
  background: linear-gradient(135deg, #2563eb, #06b6d4);
  color: #fff;
  font-size: 28px;
  font-weight: 700;
}

.identity h3 {
  margin: 12px 0 2px;
  font-size: 18px;
}

.username {
  color: var(--text-3);
  font-size: 12px;
}

.meta {
  margin-top: 20px;
  border-top: 1px solid var(--border);
  padding-top: 14px;
  text-align: left;
  font-size: 13px;

  div {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 7px 0;
  }

  span {
    color: var(--text-3);
  }
}

.role-tag {
  margin-left: 4px;
}

.section-title {
  margin: 0 0 18px;
  font-size: 15px;
}

.profile-form {
  max-width: 100%;
}

@media (max-width: 1200px) {
  .profile-grid {
    grid-template-columns: 1fr 1fr;
  }

  .identity {
    grid-column: span 2;
  }
}

@media (max-width: 800px) {
  .profile-grid {
    grid-template-columns: 1fr;
  }

  .identity {
    grid-column: span 1;
  }
}
</style>
