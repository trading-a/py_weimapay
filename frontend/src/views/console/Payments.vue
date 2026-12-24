<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { channelName, dt, money, paymentStatus, statusClass } from '../../utils/format'

const router = useRouter()
const loading = ref(false)
const items = ref<any[]>([])
const total = ref(0)
const filters = reactive({ q: '', status: '', channel: '', date_from: '', date_to: '' })
const page = ref(1)
const pageSize = ref(20)

async function load() {
  loading.value = true
  try {
    const params: any = { page: page.value, page_size: pageSize.value, ...scope.scopeParams }
    Object.entries(filters).forEach(([k, v]) => { if (v) params[k] = v })
    const res = await http.get('/console/payments', { params }) as any
    items.value = res.items
    total.value = res.total
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}

function search() { page.value = 1; load() }
function reset() { Object.assign(filters, { q: '', status: '', channel: '', date_from: '', date_to: '' }); page.value = 1; load() }
function changePage(value: number) { page.value = value; load() }
function go(id: number) { router.push(`/console/payments/${id}`) }
const scope = useScopedLoader(load)
</script>

<template>
  <div>
    <div class="page-head">
      <div><span class="eyebrow">Payments ledger</span><h1>支付订单</h1><p>当前范围：{{ scope.scopeLabel }}。每一笔订单都保留原始金额、渠道尝试、通知确认和退款记录，只有已支付状态计入成功收款。</p></div>
    </div>
    <section class="panel">
      <div class="toolbar">
        <form class="filters" @submit.prevent="search">
          <div class="search-input"><input v-model="filters.q" placeholder="订单号、商户订单号或支付单号" /></div>
          <select v-model="filters.status" class="field-select" style="width:132px" @change="search">
            <option value="">全部状态</option>
            <option v-for="(label, key) in paymentStatus" :key="key" :value="key">{{ label }}</option>
          </select>
          <select v-model="filters.channel" class="field-select" style="width:130px" @change="search">
            <option value="">全部渠道</option><option value="wechat_qr">微信支付</option><option value="alipay_qr">支付宝</option>
          </select>
          <input v-model="filters.date_from" class="field-input" type="date" style="width:132px" aria-label="开始日期" @change="search" />
          <span class="muted" style="font-size:11px">至</span>
          <input v-model="filters.date_to" class="field-input" type="date" style="width:132px" aria-label="结束日期" @change="search" />
          <button class="btn btn-primary btn-sm">筛选</button>
          <button type="button" class="btn btn-quiet btn-sm" @click="reset">重置</button>
        </form>
        <span class="spacer"></span><span class="muted" style="font-size:11px">共 {{ total }} 笔</span>
      </div>
      <div class="data-table-wrap">
        <table class="data-table" v-loading="loading">
          <thead><tr><th>支付单 / 商户订单</th><th>应用与方式</th><th>金额</th><th>已退</th><th>状态</th><th>创建时间</th><th></th></tr></thead>
          <tbody>
            <tr v-for="p in items" :key="p.id" class="clickable" @click="go(p.id)">
              <td><b class="mono" style="font-size:12px">{{ p.order_no }}</b><span class="cell-sub">{{ p.merchant_order_no }}</span></td>
              <td><b style="font-weight:600">{{ p.app_name }}</b><span class="cell-sub">{{ channelName(p.channel) }} · {{ p.api_mode === 'legacy' ? '旧版接口' : '新接口' }} · {{ p.merchant_name }}</span></td>
              <td class="num strong">{{ money(p.amount) }}</td>
              <td class="num muted">{{ p.refunded_amount ? money(p.refunded_amount) : '—' }}</td>
              <td><span class="tag" :class="statusClass(p.status)">{{ paymentStatus[p.status] || p.status }}</span></td>
              <td class="muted">{{ dt(p.created_at) }}<span class="cell-sub">更新 {{ dt(p.updated_at) }}</span></td>
              <td style="text-align:right;color:#95a097">→</td>
            </tr>
            <tr v-if="!loading && !items.length"><td colspan="7"><div class="empty"><strong>没有符合条件的订单</strong>当前范围为“{{ scope.scopeLabel }}”，可调整筛选条件、日期范围或应用视角。</div></td></tr>
          </tbody>
        </table>
      </div>
      <div v-if="total > pageSize" class="pagination-wrap"><el-pagination background layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="changePage" /></div>
    </section>
  </div>
</template>

<style scoped>.pagination-wrap { display:flex; justify-content:center; padding:18px; border-top:1px solid var(--line); }</style>
