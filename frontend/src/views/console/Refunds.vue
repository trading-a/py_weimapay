<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import ConsolePagination from '../../components/ConsolePagination.vue'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { dt, money, refundStatus, statusTagType } from '../../utils/format'

const router = useRouter()
const items = ref<any[]>([])
const loading = ref(true)
const loaded = ref(false)
const loadFailed = ref(false)
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const status = ref('')
let requestSeq = 0

const statusOptions = [
  { value: '', label: '全部状态' },
  { value: 'processing', label: '退款中' },
  { value: 'succeeded', label: '已退款' },
  { value: 'failed', label: '退款失败' },
]

async function load() {
  const seq = ++requestSeq
  loading.value = true
  loadFailed.value = false
  try {
    const res = await http.get('/console/refunds', {
      params: {
        page: page.value,
        page_size: pageSize.value,
        status: status.value || undefined,
        ...scope.scopeParams,
      },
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

function search() {
  page.value = 1
  void load()
}

function reset() {
  status.value = ''
  search()
}

function changePage() {
  void load()
}

function openPayment(item: any) {
  router.push(`/console/payments/${item.payment_id}`)
}

const scope = useScopedLoader(async () => {
  page.value = 1
  await load()
})
</script>

<template>
  <div class="console-page">
    <ConsolePageHeader
      title="退款记录"
      :description="`当前范围：${scope.scopeLabel}。查看每笔退款的金额、原因和处理结果；处理中的退款会占用可退额度，只有明确成功才从收款中扣除。`"
    />

    <form class="console-search-panel" @submit.prevent="search">
      <div class="console-search-fields">
        <el-select v-model="status" placeholder="全部状态" style="width: 160px" @change="search">
          <el-option v-for="item in statusOptions" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
      </div>
      <div class="console-search-actions">
        <el-button type="primary" native-type="submit">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </div>
      <span class="console-search-note">{{ loading && !loaded ? '正在加载…' : `共 ${total} 笔` }}</span>
    </form>

    <section class="console-table-panel">
      <div class="console-table-toolbar">
        <div class="console-table-toolbar__left">
          <span class="console-table-meta">退款记录列表</span>
        </div>
        <div class="console-table-toolbar__right">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载…' : `当前显示 ${items.length} 笔` }}</span>
        </div>
      </div>
      <el-table v-loading="loading" element-loading-text="正在加载退款记录…" :data="items" row-key="refund_id">
        <el-table-column label="退款单号" min-width="195">
          <template #default="{ row }">
            <span class="console-mono" style="font-weight: 600">{{ row.refund_id }}</span>
            <span class="console-cell-sub">{{ row.merchant_refund_no || '控制台发起' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="关联支付单" min-width="215">
          <template #default="{ row }">
            <span class="console-mono" style="font-size: 12px">{{ row.order_no }}</span>
            <span class="console-cell-sub">{{ row.merchant_order_no }} · {{ row.merchant_name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="应用" min-width="130">
          <template #default="{ row }">{{ row.app_name }}</template>
        </el-table-column>
        <el-table-column label="退款金额" width="120" align="right" header-align="right" class-name="console-numeric-column">
          <template #default="{ row }"><b class="console-number">{{ money(row.amount) }}</b></template>
        </el-table-column>
        <el-table-column label="退款原因" min-width="170" show-overflow-tooltip>
          <template #default="{ row }"><span class="console-muted">{{ row.reason || '—' }}</span></template>
        </el-table-column>
        <el-table-column label="状态" min-width="118">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ refundStatus[row.status] || row.status }}</el-tag>
            <span v-if="row.failure_reason" class="console-cell-sub">{{ row.failure_reason }}</span>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="168">
          <template #default="{ row }"><span class="console-muted">{{ dt(row.created_at) }}</span></template>
        </el-table-column>
        <el-table-column label="完成时间" width="168">
          <template #default="{ row }"><span class="console-muted">{{ dt(row.completed_at) }}</span></template>
        </el-table-column>
        <el-table-column label="操作" width="104" fixed="right" align="center" class-name="console-table-actions">
          <template #default="{ row }">
            <el-button v-if="row.payment_id" link type="primary" @click="openPayment(row)">查看支付单</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="loading" class="console-empty console-empty--small"></div>
          <div v-else-if="loadFailed" class="console-empty">
            <strong>退款记录加载失败</strong>
            <span>请检查网络或稍后重试。</span>
            <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
          </div>
          <div v-else class="console-empty">
            <strong>暂无退款记录</strong>
            <span>当前范围“{{ scope.scopeLabel }}”内没有退款，可从一笔已支付订单的详情页发起退款。</span>
          </div>
        </template>
      </el-table>
      <ConsolePagination v-if="loaded && !loadFailed" v-model:page="page" v-model:page-size="pageSize" :total="total" @change="changePage" />
    </section>
  </div>
</template>
