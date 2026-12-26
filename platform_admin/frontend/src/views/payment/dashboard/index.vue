<template>
  <div class="page-container" v-loading="loading">
    <div class="page-header">
      <div>
        <h2>平台运营总览</h2>
        <p>独立平台运营后台 · 全平台商户与支付数据</p>
      </div>
      <el-button-group>
        <el-button :type="days === 7 ? 'primary' : 'default'" @click="setDays(7)">7 天</el-button>
        <el-button :type="days === 14 ? 'primary' : 'default'" @click="setDays(14)">14 天</el-button>
        <el-button :type="days === 30 ? 'primary' : 'default'" @click="setDays(30)">30 天</el-button>
      </el-button-group>
    </div>

    <el-alert
      type="success"
      :closable="false"
      show-icon
      title="这里是平台运营后台。商户工作台已独立部署，本系统不管理单个商户的应用密钥，也不混入商户工作空间。"
      style="margin-bottom: 16px"
    />

    <template v-if="data">
      <div class="stat-grid">
        <div class="stat-card hero">
          <span>成功收款</span>
          <strong>{{ money(data.totals.paid_amount) }}</strong>
          <small>{{ data.totals.paid_count }} 笔已确认支付</small>
        </div>
        <div class="stat-card">
          <span>净收款</span>
          <strong>{{ money(data.totals.net_amount) }}</strong>
          <small>收款减退款</small>
        </div>
        <div class="stat-card">
          <span>已发生退款</span>
          <strong>{{ money(data.totals.refund_amount) }}</strong>
          <small>{{ data.totals.refund_count }} 笔退款</small>
        </div>
        <div class="stat-card">
          <span>平台佣金</span>
          <strong>{{ money(data.totals.commission_amount) }}</strong>
          <small>按成功收款时的佣金费率从预付款账户扣除</small>
        </div>
      </div>

      <div class="dash-grid">
        <el-card shadow="never">
          <template #header>
            <div class="card-head"><b>商户概况</b><el-tag type="warning">{{ data.merchants.pending }} 家待审核</el-tag></div>
          </template>
          <div class="merchant-counts">
            <div><span>全部商户</span><b>{{ data.merchants.total }}</b></div>
            <div><span>已启用</span><b>{{ data.merchants.active }}</b></div>
            <div><span>待审核</span><b>{{ data.merchants.pending }}</b></div>
            <div><span>已暂停</span><b>{{ data.merchants.suspended }}</b></div>
          </div>
          <el-table :data="data.pending_merchants" size="small" empty-text="没有待审核商户">
            <el-table-column prop="name" label="待审核商户" min-width="140" />
            <el-table-column prop="contact_name" label="联系人" width="90" />
            <el-table-column prop="created_at" label="提交时间" width="170">
              <template #default="{ row }">{{ dateTime(row.created_at) }}</template>
            </el-table-column>
          </el-table>
        </el-card>

        <el-card shadow="never">
          <template #header><div class="card-head"><b>最近创建支付单</b></div></template>
          <el-table :data="data.recent_payments" size="small">
            <el-table-column label="订单号" min-width="175">
              <template #default="{ row }">
                <b>{{ row.order_no }}</b>
                <div class="sub">{{ row.merchant_name }} · {{ row.merchant_order_no }}</div>
              </template>
            </el-table-column>
            <el-table-column label="应用" min-width="125">
              <template #default="{ row }"><router-link :to="{ path: '/payment/statistics', query: { merchant_id: String(row.merchant_id), app: row.app_public_id } }" style="color:#287052">{{ row.app_name }}</router-link></template>
            </el-table-column>
            <el-table-column label="金额" width="95" align="right">
              <template #default="{ row }">{{ money(row.amount) }}</template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }"><el-tag size="small" :type="tagType(row.status)">{{ paymentStatus[row.status] || row.status }}</el-tag></template>
            </el-table-column>
            <el-table-column label="创建时间" width="170">
              <template #default="{ row }">{{ dateTime(row.created_at) }}</template>
            </el-table-column>
          </el-table>
        </el-card>
      </div>

      <el-card shadow="never" class="quick-card">
        <template #header><b>运营入口</b></template>
        <div class="quick-links">
          <router-link to="/payment/merchants">商户审核</router-link>
          <router-link to="/payment/channels">支付渠道</router-link>
          <router-link to="/payment/payments">全平台支付订单</router-link>
          <router-link to="/payment/qrcodes">二维码资产</router-link>
          <router-link to="/payment/audit">业务审计</router-link>
          <a :href="docsUrl" target="_blank" rel="noopener">商户接口文档 ↗</a>
        </div>
      </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { http } from '@/api/request'
import { dateTime, money, paymentStatus, tagType } from '@/utils/payment'

const loading = ref(true)
const days = ref(14)
const data = ref<any>(null)
const docsUrl = import.meta.env.VITE_MERCHANT_PORTAL_URL || 'http://127.0.0.1:8000/docs'

async function load() {
  loading.value = true
  try {
    data.value = await http.get<any>('/payment-admin/overview', { params: { days: days.value } })
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    loading.value = false
  }
}
function setDays(value: number) {
  days.value = value
  load()
}
onMounted(load)
</script>

<style scoped>
.stat-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
.stat-card { background: #fff; border: 1px solid #e8e6df; border-radius: 12px; padding: 18px 20px; min-height: 118px; }
.stat-card span { display: block; color: #818a84; font-size: 12px; }
.stat-card strong { display: block; margin: 10px 0 5px; font-family: Georgia, serif; font-size: 29px; font-weight: 500; color: #1b3d31; }
.stat-card small { color: #9aa29c; font-size: 11px; }
.stat-card.hero { background: #123e32; border-color: #123e32; }
.stat-card.hero span, .stat-card.hero small { color: #a9c1b3; }
.stat-card.hero strong { color: #fffdf5; }
.dash-grid { display: grid; grid-template-columns: 0.9fr 1.1fr; gap: 16px; }
.card-head { display: flex; align-items: center; justify-content: space-between; }
.merchant-counts { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 15px; }
.merchant-counts div { background: #f6f7f4; border-radius: 8px; padding: 10px; }
.merchant-counts span { display: block; font-size: 11px; color: #8a948e; margin-bottom: 4px; }
.merchant-counts b { font-size: 21px; color: #214a3b; }
.sub { font-size: 11px; color: #929b95; margin-top: 3px; }
.quick-card { margin-top: 16px; }
.quick-links { display: flex; flex-wrap: wrap; gap: 10px; }
.quick-links a { padding: 8px 13px; background: #f1f4ee; border: 1px solid #e2e7dd; border-radius: 7px; color: #2b5d49; text-decoration: none; font-size: 13px; }
.quick-links a:hover { background: #e5efe6; }
@media (max-width: 1050px) { .stat-grid { grid-template-columns: repeat(2, 1fr); } .dash-grid { grid-template-columns: 1fr; } }
</style>
