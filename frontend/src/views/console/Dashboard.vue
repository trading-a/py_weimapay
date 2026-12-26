<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../../api/http'
import ConsolePageHeader from '../../components/ConsolePageHeader.vue'
import { useAuthStore } from '../../stores/auth'
import { useScopedLoader } from '../../composables/useScopedLoader'
import { channelName, dt, money, paymentStatus, statusTagType, timezoneLabel } from '../../utils/format'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const data = ref<any>(null)
const loading = ref(true)
const loadFailed = ref(false)
const canCreateMerchant = computed(() => auth.me?.features?.allow_merchant_registration !== false)
const showCreate = ref(route.query.new === '1' && canCreateMerchant.value)
const creating = ref(false)
const createForm = reactive({ name: '', contact_name: '', contact_email: '', contact_phone: '', remark: '' })
let requestSeq = 0

const merchant = computed(() => data.value?.merchant || auth.merchant)
const maxDaily = computed(() => Math.max(1, ...(data.value?.daily || []).map((d: any) => Math.max(d.paid_amount, d.refund_amount))))
const chartTotal = computed(() => (data.value?.daily || []).reduce((sum: number, d: any) => sum + d.paid_amount, 0))
const averageTicket = computed(() => {
  const t = data.value?.totals
  return t?.paid_count ? Math.round(t.paid_amount / t.paid_count) : 0
})
const merchantAlertTitle = computed(() => merchant.value?.status === 'suspended' ? '收款服务已暂停' : '商户申请正在审核')
const merchantAlertDescription = computed(() => `${merchant.value?.review_reason || '审核通过并开通正式收款后，才能收取真实款项。'} 现在仍可整理应用和接入配置。`)

async function load() {
  const seq = ++requestSeq
  loading.value = true
  loadFailed.value = false
  try {
    const res = await http.get('/console/summary', { params: scope.scopeParams })
    if (seq !== requestSeq) return
    data.value = res
  } catch (e) {
    if (seq !== requestSeq) return
    if (!data.value) loadFailed.value = true
    ElMessage.error((e as Error).message)
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

async function createMerchant() {
  if (!canCreateMerchant.value) {
    showCreate.value = false
    ElMessage.warning('平台暂未开放新商户注册')
    return
  }
  if (!createForm.name.trim()) { ElMessage.warning('请填写商户名称'); return }
  creating.value = true
  try {
    await http.post('/console/merchants', createForm)
    await auth.fetchMe()
    ElMessage.success('商户申请已创建，等待平台审核')
    showCreate.value = false
    createForm.name = ''
    await router.replace('/console')
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message)
  } finally {
    creating.value = false
  }
}

const scope = useScopedLoader(load)
</script>

<template>
  <div class="console-page dashboard">
    <template v-if="data?.needs_merchant && auth.me?.platform_admin_entry">
      <ConsolePageHeader
        title="平台管理员账号已登录"
        description="当前账号拥有平台管理入口，但不会在商户控制台中显示商户审核、支付渠道或跨商户数据。"
      />
      <section class="console-card dashboard-notice">
        <h3>前往独立的平台运营后台</h3>
        <p class="console-muted">平台管理员使用自己的账号体系、菜单和审计，与商户控制台分开。点击左侧“平台管理”或下方按钮，通过短时登录凭据进入平台运营后台。</p>
        <a href="/api/auth/platform-entry" target="_blank" rel="noopener">
          <el-button type="primary">进入平台管理后台</el-button>
        </a>
        <p class="console-muted dashboard-notice__foot">需要使用商户控制台管理应用和收款时，请使用独立的商户账号登录，不要把商户归属加到平台员工账号上。</p>
      </section>
    </template>

    <template v-else-if="data?.needs_merchant && !canCreateMerchant">
      <ConsolePageHeader
        title="新商户注册暂未开放"
        description="平台管理员已暂时关闭新商户注册。你的账号仍然有效；新商户注册开放后可以创建并管理自己的商户。"
      />
      <section class="console-card dashboard-notice">
        <h3>暂时不能创建新的商户工作空间</h3>
        <p class="console-muted">平台当前暂未开放新商户注册。开放后你可以在控制台创建并管理自己的商户；当前仍可在账号设置中修改个人资料和密码。</p>
      </section>
    </template>

    <template v-else-if="data?.needs_merchant">
      <ConsolePageHeader
        title="先创建一个商户工作空间"
        description="你的账号已经准备好了。创建商户后可以准备应用、查看支付订单和经营数据；审核通过后即可开通正式收款。"
      />
      <div class="dashboard-onboard">
        <section class="console-card dashboard-onboard__form">
          <div class="console-card__head">
            <div><h3>填写基本资料</h3><p>填写商户名称和联系人信息即可提交审核；实名和资质材料由实际签约的支付渠道办理，这里不需要上传证件。</p></div>
          </div>
          <form class="console-form-grid" @submit.prevent="createMerchant">
            <div class="console-form-item full">
              <label>商户名称 *</label>
              <el-input v-model="createForm.name" placeholder="例如：青禾数字服务" maxlength="100" />
            </div>
            <div class="console-form-item">
              <label>联系人</label>
              <el-input v-model="createForm.contact_name" placeholder="姓名" />
            </div>
            <div class="console-form-item">
              <label>联系电话</label>
              <el-input v-model="createForm.contact_phone" placeholder="便于审核联系" />
            </div>
            <div class="console-form-item full">
              <label>备注</label>
              <el-input v-model="createForm.remark" placeholder="主要业务或接入说明（可选）" maxlength="500" />
            </div>
            <div class="full console-form-actions">
              <el-button type="primary" native-type="submit" :loading="creating">{{ creating ? '正在创建…' : '创建并提交审核' }}</el-button>
            </div>
          </form>
        </section>
        <aside class="console-card dashboard-onboard__steps">
          <div class="console-card__head"><div><h3>接下来需要完成</h3><p>提交资料后由平台审核，审核通过并开通正式收款后，才能收取真实款项。</p></div></div>
          <div class="dashboard-step"><b>1</b><div><h4>创建商户</h4><p>生成待审核的商户资料，你自动成为所有者。</p></div></div>
          <div class="dashboard-step"><b>2</b><div><h4>审核通过后配置应用</h4><p>按接口文档配置应用并获取接入信息。</p></div></div>
          <div class="dashboard-step"><b>3</b><div><h4>联调并上线</h4><p>如需技术对接，可按接口文档完成联调；开通正式收款后即可上线。</p></div></div>
        </aside>
      </div>
    </template>

    <div v-else-if="data" v-loading="loading" element-loading-text="正在加载经营概览…" class="dashboard-content">
      <ConsolePageHeader title="经营概览">
        <template #description>
          你好，{{ auth.displayName }}。{{ merchant?.name }} · {{ scope.scopeLabel }}，过去 14 天的收款表现。数据按{{ timezoneLabel(data.range.timezone) }}自然日汇总，金额为实际发生的支付与退款。
        </template>
        <template #actions>
          <el-button v-if="canCreateMerchant" @click="showCreate = true">＋ 新建商户</el-button>
          <el-button type="primary" @click="router.push('/console/apps')">管理收款应用</el-button>
        </template>
      </ConsolePageHeader>

      <el-alert
        v-if="merchant && merchant.status !== 'active'"
        class="console-alert"
        type="warning"
        :closable="false"
        show-icon
        :title="merchantAlertTitle"
        :description="merchantAlertDescription"
      />

      <div class="console-metrics">
        <div class="console-metric console-metric--primary">
          <div class="console-metric__label">成功收款</div>
          <div class="console-metric__value">{{ money(data.totals.paid_amount) }}</div>
          <div class="console-metric__sub">{{ data.totals.paid_count }} 笔已确认支付</div>
        </div>
        <div class="console-metric">
          <div class="console-metric__label">已退款</div>
          <div class="console-metric__value">{{ money(data.totals.refund_amount) }}</div>
          <div class="console-metric__sub">{{ data.totals.refund_count }} 笔退款</div>
        </div>
        <div class="console-metric">
          <div class="console-metric__label">净收款</div>
          <div class="console-metric__value">{{ money(data.totals.net_amount) }}</div>
          <div class="console-metric__sub">成功收款减退款</div>
        </div>
        <div class="console-metric console-metric--warning">
          <div class="console-metric__label">平台佣金</div>
          <div class="console-metric__value">{{ money(data.totals.commission_amount) }}</div>
          <div class="console-metric__sub">按成功收款时的佣金费率从预付款账户扣除</div>
        </div>
      </div>

      <div class="dashboard-grid">
        <section class="console-card dashboard-chart">
          <div class="console-card__head">
            <div><h3>每日成功收款</h3><p>{{ data.range.from }} 至 {{ data.range.to }} · {{ timezoneLabel(data.range.timezone) }}</p></div>
            <div class="dashboard-chart__legend">
              <span>区间收款 <b>{{ money(chartTotal) }}</b></span>
              <span><i class="paid"></i>成功收款</span>
              <span><i class="refund"></i>退款</span>
            </div>
          </div>
          <div class="dashboard-chart__body">
            <div class="dashboard-chart__axis"><span>{{ money(maxDaily) }}</span><span>{{ money(Math.round(maxDaily / 2)) }}</span><span>¥0</span></div>
            <div class="dashboard-chart__bars">
              <div v-for="(d, i) in data.daily" :key="d.date" class="dashboard-bar" :title="`${d.date} 收款 ${money(d.paid_amount)}，退款 ${money(d.refund_amount)}`">
                <div class="dashboard-bar__stack">
                  <div v-if="d.refund_amount" class="dashboard-bar__refund" :style="{ height: Math.max(2, d.refund_amount / maxDaily * 170) + 'px' }"></div>
                  <div v-if="d.paid_amount" class="dashboard-bar__paid" :style="{ height: Math.max(4, d.paid_amount / maxDaily * 170) + 'px' }"></div>
                  <div v-if="!d.paid_amount && !d.refund_amount" class="dashboard-bar__zero"></div>
                </div>
                <span v-if="i % 2 === 0 || i === data.daily.length - 1">{{ d.date.slice(5) }}</span>
              </div>
            </div>
          </div>
        </section>

        <aside class="console-card dashboard-quality">
          <div class="console-card__head"><div><h3>收款质量</h3><p>当前统计周期内的关键指标</p></div></div>
          <div class="console-detail-list">
            <div><span>期间创建支付单</span><b>{{ data.totals.created_count }}</b></div>
            <div><span>成功确认笔数</span><b>{{ data.totals.paid_count }}</b></div>
            <div><span>平均成功单金额</span><b>{{ money(averageTicket) }}</b></div>
            <div><span>成功退款笔数</span><b>{{ data.totals.refund_count }}</b></div>
          </div>
          <el-button style="width: 100%; margin-top: 16px" @click="router.push('/console/payments')">查看全部支付单</el-button>
        </aside>
      </div>

      <section class="console-card console-card--table">
        <div class="console-card__head">
          <div><h3>最近支付单</h3><p>新创建的订单会出现在这里</p></div>
          <el-button link type="primary" @click="router.push('/console/payments')">全部订单</el-button>
        </div>
        <el-table :data="data.recent_payments" row-key="id" class="console-clickable-table" @row-click="(row: any) => router.push(`/console/payments/${row.id}`)">
          <el-table-column label="订单 / 商户订单号" min-width="230">
            <template #default="{ row }">
              <span class="console-mono" style="font-weight: 600">{{ row.order_no }}</span>
              <span class="console-cell-sub">{{ row.merchant_order_no }}</span>
            </template>
          </el-table-column>
          <el-table-column label="应用与渠道" min-width="160">
            <template #default="{ row }">{{ row.app_name }}<span class="console-cell-sub">{{ channelName(row.channel) }}</span></template>
          </el-table-column>
          <el-table-column label="金额" width="124" align="right" header-align="right" class-name="console-numeric-column">
            <template #default="{ row }"><b class="console-number">{{ money(row.amount) }}</b></template>
          </el-table-column>
          <el-table-column label="状态" width="104">
            <template #default="{ row }"><el-tag :type="statusTagType(row.status)" size="small">{{ paymentStatus[row.status] || row.status }}</el-tag></template>
          </el-table-column>
          <el-table-column label="创建时间" width="168">
            <template #default="{ row }"><span class="console-muted">{{ dt(row.created_at) }}</span></template>
          </el-table-column>
          <template #empty>
            <div class="console-empty"><strong>还没有支付单</strong><span>完成应用配置并创建第一笔支付后，订单会显示在这里。</span></div>
          </template>
        </el-table>
      </section>
    </div>

    <div v-else v-loading="loading" element-loading-text="正在加载经营概览…" class="console-card dashboard-loading">
      <div v-if="loadFailed && !loading" class="console-empty">
        <strong>经营概览加载失败</strong>
        <span>请检查网络或稍后重试。</span>
        <el-button type="primary" plain size="small" @click="load">重新加载</el-button>
      </div>
    </div>

    <el-dialog v-model="showCreate" title="新建商户" width="480px" class="console-dialog" :close-on-click-modal="false">
      <form class="console-form-grid" @submit.prevent="createMerchant">
        <div class="console-form-item full"><label>商户名称 *</label><el-input v-model="createForm.name" maxlength="100" /></div>
        <div class="console-form-item"><label>联系人</label><el-input v-model="createForm.contact_name" /></div>
        <div class="console-form-item"><label>联系电话</label><el-input v-model="createForm.contact_phone" /></div>
        <div class="console-form-item full"><label>备注</label><el-input v-model="createForm.remark" type="textarea" :rows="3" maxlength="500" /></div>
        <el-alert class="console-alert full" type="info" :closable="false" show-icon title="新商户会进入待审核状态，当前账号自动成为所有者，并切换到新商户工作空间。" />
        <div class="full console-form-actions">
          <el-button @click="showCreate = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="creating">{{ creating ? '创建中…' : '创建商户' }}</el-button>
        </div>
      </form>
    </el-dialog>
  </div>
</template>

<style scoped>
.dashboard { min-height: 420px; }
.dashboard-content { display: flex; min-width: 0; flex-direction: column; gap: 16px; }
.dashboard-loading { min-height: 360px; }
.dashboard-notice { max-width: 780px; }
.dashboard-notice h3 { margin: 0 0 8px; font-size: 16px; }
.dashboard-notice p { margin: 0 0 16px; font-size: 13px; line-height: 1.8; }
.dashboard-notice__foot { margin: 18px 0 0 !important; font-size: 12px !important; }
.dashboard-onboard { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(280px, 0.9fr); gap: 16px; align-items: start; }
.dashboard-onboard__form .console-card__head { margin-bottom: 16px; }
.dashboard-onboard__steps { display: flex; flex-direction: column; gap: 18px; }
.dashboard-step { display: flex; align-items: flex-start; gap: 12px; }
.dashboard-step > b { display: grid; width: 28px; height: 28px; flex: 0 0 auto; place-items: center; color: var(--console-primary); font-size: 13px; background: var(--console-primary-soft); border-radius: 4px; }
.dashboard-step h4 { margin: 3px 0 4px; font-size: 13px; }
.dashboard-step p { margin: 0; color: var(--console-text-3); font-size: 12px; line-height: 1.7; }
.dashboard-grid { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(260px, 0.65fr); gap: 16px; align-items: stretch; }
.dashboard-chart__legend { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 12px; color: var(--console-text-3); font-size: 11px; }
.dashboard-chart__legend b { margin-left: 4px; color: var(--console-text-1); font-size: 14px; }
.dashboard-chart__legend i { display: inline-block; width: 8px; height: 8px; margin-right: 5px; border-radius: 2px; vertical-align: middle; }
.dashboard-chart__legend i.paid { background: #2563eb; }
.dashboard-chart__legend i.refund { background: #f59e0b; }
.dashboard-chart__body { display: flex; gap: 12px; height: 224px; padding-bottom: 20px; }
.dashboard-chart__axis { display: flex; min-width: 66px; height: 175px; flex-direction: column; justify-content: space-between; padding-bottom: 21px; color: var(--console-text-3); font-size: 10px; text-align: right; }
.dashboard-chart__bars { display: flex; flex: 1; align-items: stretch; gap: min(14px, 1.2vw); min-width: 0; padding-top: 5px; border-bottom: 1px solid var(--console-border); }
.dashboard-bar { position: relative; display: flex; min-width: 10px; flex: 1; flex-direction: column; align-items: center; justify-content: flex-end; gap: 9px; height: 100%; }
.dashboard-bar__stack { display: flex; width: 100%; height: 171px; align-items: flex-end; justify-content: center; gap: 3px; }
.dashboard-bar__paid, .dashboard-bar__refund { min-height: 2px; border-radius: 2px 2px 0 0; transition: height 0.35s ease; }
.dashboard-bar__paid { width: min(18px, 44%); background: #2563eb; }
.dashboard-bar__refund { width: min(9px, 24%); background: #f59e0b; }
.dashboard-bar__zero { width: 40%; height: 2px; background: var(--console-border); }
.dashboard-bar > span { position: absolute; bottom: -21px; color: var(--console-text-3); font-size: 10px; white-space: nowrap; }
.dashboard-quality .console-detail-list { margin-top: -4px; }
.console-card--table { padding: 16px; }
@media (max-width: 1080px) {
  .dashboard-grid, .dashboard-onboard { grid-template-columns: 1fr; }
}
@media (max-width: 700px) {
  .dashboard-chart__legend { display: none; }
  .dashboard-chart__axis { min-width: 52px; }
  .dashboard-chart__body { gap: 6px; }
  .dashboard-bar__paid { width: 55%; }
  .dashboard-bar__refund { width: 30%; }
}
</style>
