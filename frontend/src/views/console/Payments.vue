<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import ConsolePagination from '../../components/ConsolePagination.vue'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { channelName, dt, money, paymentStatus, statusTagType } from '../../utils/format'

const router = useRouter()
const route = useRoute()
const loading = ref(true)
const loaded = ref(false)
const loadFailed = ref(false)
const items = ref<any[]>([])
const total = ref(0)
const filters = reactive({ q: '', status: '', channel: '' })
const qrcodePublicId = ref(typeof route.query.qrcode_public_id === 'string' ? route.query.qrcode_public_id : '')
const dateRange = ref<[string, string] | null>(null)
const page = ref(1)
const pageSize = ref(20)
const channels = ref<any[]>([])
const fallbackChannels = [
  { code: 'wechat_qr', display_name: '微信支付' },
  { code: 'alipay_qr', display_name: '支付宝' },
]
const channelOptions = computed(() => channels.value.length ? channels.value : fallbackChannels)
let requestSeq = 0

function channelTag(code: string) {
  if (code === 'alipay_qr') return 'primary'
  if (code === 'wechat_qr' || code === 'wechat') return 'success'
  return 'info'
}

async function load() {
  const seq = ++requestSeq
  loading.value = true
  loadFailed.value = false
  try {
    const params: Record<string, unknown> = {
      page: page.value,
      page_size: pageSize.value,
      ...scope.scopeParams,
    }
    if (filters.q.trim()) params.q = filters.q.trim()
    if (filters.status) params.status = filters.status
    if (filters.channel) params.channel = filters.channel
    if (qrcodePublicId.value) params.qrcode_public_id = qrcodePublicId.value
    if (dateRange.value?.[0]) params.date_from = dateRange.value[0]
    if (dateRange.value?.[1]) params.date_to = dateRange.value[1]
    const res = await http.get('/console/payments', { params }) as any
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

async function loadChannels() {
  try {
    const res = await http.get('/console/channels') as any
    channels.value = res.items || []
  } catch { /* 渠道列表读取失败时保留内置选项 */ }
}

function search() {
  page.value = 1
  void load()
}

function reset() {
  Object.assign(filters, { q: '', status: '', channel: '' })
  dateRange.value = null
  qrcodePublicId.value = ''
  if (route.query.qrcode_public_id) {
    void router.replace({ query: { ...route.query, qrcode_public_id: undefined } })
  }
  search()
}

function clearQrcodeFilter() {
  qrcodePublicId.value = ''
  if (route.query.qrcode_public_id) {
    void router.replace({ query: { ...route.query, qrcode_public_id: undefined } })
  }
  search()
}

function changePage() {
  void load()
}

function go(id: number) {
  router.push(`/console/payments/${id}`)
}

const scope = useScopedLoader(async () => {
  page.value = 1
  await load()
})
onMounted(() => { void loadChannels() })
</script>

<template>
  <div class="console-page">
    <ConsolePageHeader
      title="支付订单"
      :description="`当前范围：${scope.scopeLabel}。查看每笔订单的金额、支付渠道、状态与退款情况，只有已支付状态计入成功收款。`"
    />

    <form class="console-search-panel" @submit.prevent="search">
      <div class="console-search-fields">
        <el-input
          v-model="filters.q"
          class="console-search-keyword"
          clearable
          placeholder="订单号、商户订单号或支付单号"
          @clear="search"
          @keyup.enter="search"
        />
        <el-select v-model="filters.status" placeholder="全部状态" clearable @change="search">
          <el-option v-for="(label, key) in paymentStatus" :key="key" :label="label" :value="key" />
        </el-select>
        <el-select v-model="filters.channel" placeholder="全部渠道" clearable @change="search">
          <el-option v-for="item in channelOptions" :key="item.code" :label="item.display_name" :value="item.code" />
        </el-select>
        <el-date-picker
          v-model="dateRange"
          class="console-search-date"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          unlink-panels
          @change="search"
        />
      </div>
      <div class="console-search-actions">
        <el-button type="primary" native-type="submit">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </div>
      <span class="console-search-note">{{ loading && !loaded ? '正在加载…' : `共 ${total} 笔` }}</span>
    </form>
    <div v-if="qrcodePublicId" class="qr-filter-chip" style="display:flex;align-items:center;gap:8px;margin:-4px 0 12px;padding:8px 12px;border:1px solid #bfdbfe;border-radius:8px;background:#eff6ff;color:#1e40af;font-size:12px">
      当前按收款二维码筛选：<code class="console-mono">{{ qrcodePublicId }}</code>
      <el-button link type="primary" @click="clearQrcodeFilter">清除筛选</el-button>
    </div>

    <section class="console-table-panel">
      <div class="console-table-toolbar">
        <div class="console-table-toolbar__left">
          <span class="console-table-meta">支付订单列表</span>
        </div>
        <div class="console-table-toolbar__right">
          <span class="console-table-meta">{{ loading && !loaded ? '正在加载…' : `当前显示 ${items.length} 笔` }}</span>
        </div>
      </div>
      <el-table
        v-loading="loading"
        element-loading-text="正在加载支付订单…"
        :data="items"
        row-key="id"
        class="console-clickable-table"
        @row-click="(row: any) => go(row.id)"
      >
        <el-table-column label="支付单号 / 商户订单号" min-width="230">
          <template #default="{ row }">
            <span class="console-mono" style="font-weight: 600">{{ row.order_no }}</span>
            <span class="console-cell-sub console-mono">{{ row.merchant_order_no || '—' }}</span>
            <el-tag v-if="row.business_type === 'recharge'" type="warning" size="small" style="margin-left: 6px">充值收款</el-tag>
            <span v-if="row.business_type === 'recharge' && row.beneficiary_merchant_name" class="console-cell-sub">充值商户：{{ row.beneficiary_merchant_name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="应用" min-width="150">
          <template #default="{ row }">
            <span>{{ row.app_name }}</span>
            <span class="console-cell-sub">{{ row.merchant_name }}</span>
          </template>
        </el-table-column>
        <el-table-column label="支付渠道" width="112">
          <template #default="{ row }">
            <el-tag :type="channelTag(row.channel)" size="small" effect="plain">{{ channelName(row.channel) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="收款二维码" min-width="150">
          <template #default="{ row }">
            <span>{{ row.qrcode_name || '—' }}</span>
            <span v-if="row.qrcode_public_id" class="console-cell-sub console-mono">{{ row.qrcode_public_id }}</span>
          </template>
        </el-table-column>
        <el-table-column label="实付金额" width="126" align="right" header-align="right" class-name="console-numeric-column">
          <template #default="{ row }"><b class="console-number">{{ money(row.amount) }}</b><span v-if="row.order_amount && row.order_amount !== row.amount" class="console-cell-sub">下单 {{ money(row.order_amount) }}</span></template>
        </el-table-column>
        <el-table-column label="已退金额" width="126" align="right" header-align="right" class-name="console-numeric-column">
          <template #default="{ row }">
            <span class="console-number" :class="{ 'console-muted': !row.refunded_amount }">{{ row.refunded_amount ? money(row.refunded_amount) : '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="支付状态" width="108">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ paymentStatus[row.status] || row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="168">
          <template #default="{ row }"><span class="console-muted">{{ dt(row.created_at) }}</span></template>
        </el-table-column>
        <el-table-column label="支付时间" width="168">
          <template #default="{ row }">
            <span v-if="row.paid_at" class="console-muted">{{ dt(row.paid_at) }}</span>
            <span v-else class="console-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="78" fixed="right" align="center" class-name="console-table-actions">
          <template #default="{ row }">
            <el-button link type="primary" @click.stop="go(row.id)">查看</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <div v-if="loading" class="console-empty console-empty--small"></div>
          <div v-else-if="loadFailed" class="console-empty">
            <strong>支付订单加载失败</strong>
            <span>请检查网络或稍后重试。</span>
            <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
          </div>
          <div v-else class="console-empty">
            <strong>没有符合条件的订单</strong>
            <span>当前范围为“{{ scope.scopeLabel }}”，可调整筛选条件、日期范围或应用视角。</span>
          </div>
        </template>
      </el-table>
      <ConsolePagination v-if="loaded && !loadFailed" v-model:page="page" v-model:page-size="pageSize" :total="total" @change="changePage" />
    </section>
  </div>
</template>
