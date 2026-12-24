<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { dt, money, refundStatus, statusClass } from '../../utils/format'

const router = useRouter()
const items = ref<any[]>([])
const loading = ref(false)
const total = ref(0)
const page = ref(1)
const pageSize = 20
const status = ref('')

async function load() {
  loading.value = true
  try {
    const res = await http.get('/console/refunds', { params: { page: page.value, page_size: pageSize, status: status.value || undefined, ...scope.scopeParams } }) as any
    items.value = res.items
    total.value = res.total
  } catch (e) { ElMessage.error((e as Error).message) } finally { loading.value = false }
}
function change(value: string) { status.value = value; page.value = 1; load() }
function changePage(value: number) { page.value = value; load() }
const scope = useScopedLoader(load)
</script>

<template>
  <div>
    <div class="page-head"><div><span class="eyebrow">Refund ledger</span><h1>退款记录</h1><p>当前范围：{{ scope.scopeLabel }}。查看每笔退款的金额、原因和处理结果；处理中的退款会占用可退额度，只有明确成功才从商户收款中扣除。</p></div></div>
    <section class="panel">
      <div class="toolbar"><div class="filters"><button class="btn btn-sm" :class="status === '' ? 'btn-primary' : 'btn-ghost'" @click="change('')">全部</button><button class="btn btn-sm" :class="status === 'processing' ? 'btn-primary' : 'btn-ghost'" @click="change('processing')">退款中</button><button class="btn btn-sm" :class="status === 'succeeded' ? 'btn-primary' : 'btn-ghost'" @click="change('succeeded')">已退款</button><button class="btn btn-sm" :class="status === 'failed' ? 'btn-primary' : 'btn-ghost'" @click="change('failed')">退款失败</button></div><span class="spacer"></span><span class="muted" style="font-size:11px">共 {{ total }} 笔</span></div>
      <div class="data-table-wrap"><table class="data-table" v-loading="loading">
        <thead><tr><th>退款单</th><th>关联支付单</th><th>应用</th><th>金额</th><th>原因</th><th>状态</th><th>创建 / 完成时间</th><th></th></tr></thead>
        <tbody>
          <tr v-for="r in items" :key="r.refund_id"><td><b class="mono" style="font-size:12px">{{ r.refund_id }}</b><span class="cell-sub">{{ r.merchant_refund_no || '控制台发起' }}</span></td><td><b class="mono" style="font-size:11px">{{ r.order_no }}</b><span class="cell-sub">{{ r.merchant_order_no }} · {{ r.merchant_name }}</span></td><td><b>{{ r.app_name }}</b></td><td class="num strong">{{ money(r.amount) }}</td><td class="muted" style="max-width:220px">{{ r.reason || '—' }}</td><td><span class="tag" :class="statusClass(r.status)">{{ refundStatus[r.status] || r.status }}</span><span v-if="r.failure_reason" class="cell-sub">{{ r.failure_reason }}</span></td><td class="muted">{{ dt(r.created_at) }}<span class="cell-sub">完成 {{ dt(r.completed_at) }}</span></td><td style="text-align:right"><button v-if="r.payment_id" class="btn btn-quiet btn-sm" @click="router.push(`/console/payments/${r.payment_id}`)">查看支付 →</button></td></tr>
          <tr v-if="!loading && !items.length"><td colspan="8"><div class="empty"><strong>暂无退款记录</strong>当前范围“{{ scope.scopeLabel }}”内没有退款，可从一笔已支付订单的详情页发起退款。</div></td></tr>
        </tbody>
      </table></div>
      <div v-if="total > pageSize" class="pager"><el-pagination background layout="prev, pager, next" :total="total" :page-size="pageSize" :current-page="page" @current-change="changePage" /></div>
    </section>
  </div>
</template>
<style scoped>.pager{display:flex;justify-content:center;padding:18px;border-top:1px solid var(--line)}</style>
