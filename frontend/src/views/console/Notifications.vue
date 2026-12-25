<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import ConsolePagination from '../../components/ConsolePagination.vue'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { useAuthStore } from '../../stores/auth'
import { dt, eventLabel, notifyStatus, statusTagType } from '../../utils/format'

const auth = useAuthStore()
const items = ref<any[]>([])
const loading = ref(true)
const loaded = ref(false)
const loadFailed = ref(false)
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const resendingId = ref<number | null>(null)
let requestSeq = 0

async function load() {
  const seq = ++requestSeq
  loading.value = true
  loadFailed.value = false
  try {
    const res = await http.get('/console/notifications', {
      params: { page: page.value, page_size: pageSize.value, ...scope.scopeParams },
    }) as any
    if (seq !== requestSeq) return
    items.value = res.items || []
    total.value = res.total || 0
    loaded.value = true
  } catch (e) {
    if (seq !== requestSeq) return
    if (!loaded.value) loadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

async function resend(item: any) {
  try {
    await ElMessageBox.confirm(
      `将向 ${item.app_name || '该应用'} 重新发送“${eventLabel(item.event_type)}”通知，是否继续？`,
      '确认重发通知',
      { type: 'warning', customClass: 'console-message-box' },
    )
  } catch { return }
  resendingId.value = item.id
  try {
    await http.post(`/console/notifications/${item.id}/resend`)
    ElMessage.success('已安排重新发送')
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    resendingId.value = null
  }
}

function canResend() {
  return auth.can('merchant:notifications:resend')
}

function changePage() {
  void load()
}

const scope = useScopedLoader(async () => {
  page.value = 1
  await load()
})
</script>

<template>
  <div class="console-page">
    <ConsolePageHeader
      title="通知记录"
      :description="`当前范围：${scope.scopeLabel}。支付成功后，系统会按订单登记的通知地址发送通知；一次失败不会影响已确认的收款。`"
    />
    <el-alert
      class="console-alert"
      type="info"
      :closable="false"
      show-icon
      title="没有登记通知地址的订单不会发送通知。通知连续失败时，请先确认通知地址能正常访问，再在本页重试。"
    />

    <section class="console-table-panel">
      <div class="console-table-toolbar">
        <div class="console-table-toolbar__left">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载通知记录…' : `共 ${total} 条通知记录` }}</span>
        </div>
        <div class="console-table-toolbar__right">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载…' : `当前显示 ${items.length} 条` }}</span>
        </div>
      </div>
      <el-table v-loading="loading" element-loading-text="正在加载通知记录…" :data="items" row-key="id">
        <el-table-column label="事件" min-width="160">
          <template #default="{ row }">
            <span style="font-weight: 600">{{ eventLabel(row.event_type) }}</span>
            <span class="console-cell-sub console-mono">{{ row.event_id }}</span>
          </template>
        </el-table-column>
        <el-table-column label="应用" min-width="130">
          <template #default="{ row }"><span style="font-weight: 600">{{ row.app_name }}</span></template>
        </el-table-column>
        <el-table-column label="支付单 / 商户订单" min-width="200">
          <template #default="{ row }">
            <span class="console-mono" style="font-size: 12px">{{ row.payment_public_id || '—' }}</span>
            <span class="console-cell-sub">{{ row.merchant_order_no }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="106">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ notifyStatus[row.status] || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="发送次数" width="90" align="right" header-align="right" class-name="console-numeric-column">
          <template #default="{ row }">{{ row.attempts }}</template>
        </el-table-column>
        <el-table-column label="最近结果" min-width="145" show-overflow-tooltip>
          <template #default="{ row }">
            <span
              class="console-muted"
              :title="row.last_error || (row.last_http_status ? `响应状态 ${row.last_http_status}` : '')"
            >
              {{ row.last_http_status ? (row.last_http_status >= 200 && row.last_http_status < 300 ? '已收到响应' : `响应状态 ${row.last_http_status}`) : (row.last_error ? '发送异常' : '—') }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="下次发送 / 送达时间" width="185">
          <template #default="{ row }">
            <span class="console-muted">{{ row.delivered_at ? dt(row.delivered_at) : dt(row.next_attempt_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="104" fixed="right" align="center" class-name="console-table-actions">
          <template #default="{ row }">
            <el-button
              v-if="canResend() && ['failed', 'delivered'].includes(row.status)"
              link
              type="primary"
              :loading="resendingId === row.id"
              @click="resend(row)"
            >{{ row.status === 'delivered' ? '重新发送' : '重试' }}</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="loading" class="console-empty console-empty--small"></div>
          <div v-else-if="loadFailed" class="console-empty">
            <strong>通知记录加载失败</strong>
            <span>请检查网络或稍后重试。</span>
            <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
          </div>
          <div v-else class="console-empty">
            <strong>暂无通知记录</strong>
            <span>当前范围“{{ scope.scopeLabel }}”内还没有通知记录。</span>
          </div>
        </template>
      </el-table>
      <ConsolePagination v-if="loaded && !loadFailed" v-model:page="page" v-model:page-size="pageSize" :total="total" @change="changePage" />
    </section>
  </div>
</template>
