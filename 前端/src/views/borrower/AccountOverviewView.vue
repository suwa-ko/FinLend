<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { accountApi } from '@/api'
import { ApiError } from '@/utils/request'
import { fmtDateTime, fmtMoney } from '@/utils/format'
import ErrorState from '@/components/ErrorState.vue'
import EmptyState from '@/components/EmptyState.vue'
import { useCompactLayout } from '@/utils/compactLayout'
import { isAndroid } from '@/utils/client'

const router = useRouter()
const compact = useCompactLayout()

const overview = ref(null)
const flows = ref([])
const total = ref(0)
const page = reactive({ offset: 0, limit: 10 })
const loading = ref(false)
const loadError = ref('')

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const [acc, flowPage] = await Promise.all([
      accountApi.overview(),
      accountApi.flows({ offset: page.offset, limit: page.limit })
    ])
    overview.value = acc
    flows.value = flowPage.items
    total.value = flowPage.total
  } catch (e) {
    loadError.value = e instanceof ApiError ? e.message : '账户数据加载失败'
  } finally {
    loading.value = false
  }
}

function onPageChange(p) {
  page.offset = (p - 1) * page.limit
  load()
}

onMounted(load)
</script>

<template>
  <div>
    <h2 v-if="!isAndroid" class="page-title">我的账户</h2>
    <p v-if="!isAndroid" class="page-desc">
      查看模拟资金、授信占用和最近的入账与出账。
    </p>

    <ErrorState v-if="loadError" :message="loadError" @retry="load" />

    <div v-else v-loading="loading">
      <div class="stat-row account-stats" v-if="overview">
        <div class="stat-card balance-card">
          <div class="stat-label">账户余额</div>
          <div class="stat-value money">{{ fmtMoney(overview.balance) }}</div>
          <div class="stat-hint">当前模拟现金</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">授信额度</div>
          <div class="stat-value money">{{ fmtMoney(overview.credit_line) }}</div>
          <div class="stat-hint">管理员可调整</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">已占用授信</div>
          <div class="stat-value money">{{ fmtMoney(overview.occupied_credit) }}</div>
          <div class="stat-hint">已放款未结清的未还本金</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">可用额度</div>
          <div class="stat-value money">{{ fmtMoney(overview.available_credit) }}</div>
          <div class="stat-hint">可用于申请的剩余额度</div>
        </div>
      </div>

      <div class="panel">
        <div class="toolbar" style="margin-bottom: 12px">
          <h3 class="panel-title" style="margin: 0">账户流水</h3>
          <div class="spacer" />
          <el-button text @click="load">刷新</el-button>
        </div>
        <div v-if="compact" class="compact-list">
          <article v-for="row in flows" :key="row.biz_no" class="compact-row">
            <div class="compact-row-head">
              <strong>{{ row.remark || (row.direction === 'IN' ? '入账' : '出账') }}</strong>
              <span :class="['money', row.direction === 'IN' ? 'in' : 'out']">
                {{ row.direction === 'IN' ? '+' : '-' }}{{ fmtMoney(row.amount) }}
              </span>
            </div>
            <p class="compact-meta">{{ fmtDateTime(row.created_at) }} · 记账后余额 {{ fmtMoney(row.balance_after) }}</p>
            <p class="compact-meta">{{ row.biz_no }}</p>
          </article>
          <EmptyState v-if="!flows.length" description="暂无账户流水" />
        </div>
        <el-table v-else :data="flows" size="small" border>
          <el-table-column label="方向" width="90" align="center">
            <template #default="{ row }">
              <el-tag :type="row.direction === 'IN' ? 'success' : 'warning'" size="small">
                {{ row.direction === 'IN' ? '入账' : '出账' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="金额" align="right" width="140">
            <template #default="{ row }">
              <span :class="['money', row.direction === 'IN' ? 'in' : 'out']">
                {{ row.direction === 'IN' ? '+' : '-' }}{{ fmtMoney(row.amount) }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="记账后余额" align="right" width="150">
            <template #default="{ row }"><span class="money">{{ fmtMoney(row.balance_after) }}</span></template>
          </el-table-column>
          <el-table-column prop="biz_no" label="业务编号" width="180" />
          <el-table-column prop="remark" label="摘要" min-width="160" />
          <el-table-column label="时间" width="150">
            <template #default="{ row }">{{ fmtDateTime(row.created_at) }}</template>
          </el-table-column>
          <template #empty>
            <EmptyState description="暂无流水（新注册账户余额为 0）" />
          </template>
        </el-table>
        <div v-if="total > page.limit" class="pager">
          <el-pagination
            :layout="compact ? 'prev, pager, next' : 'prev, pager, next, total'"
            :pager-count="5"
            :total="total"
            :page-size="page.limit"
            :current-page="page.offset / page.limit + 1"
            @current-change="onPageChange"
          />
        </div>
      </div>

      <div v-if="!isAndroid" class="panel">
        <h3 class="panel-title">快捷入口</h3>
        <el-button @click="router.push('/applications')">查看我的申请</el-button>
        <el-button @click="router.push('/products')">继续借款</el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.account-stats { margin-bottom: 20px; }
.balance-card {
  background: var(--finlend-navy);
  border-color: var(--finlend-navy);
  color: #fff;
}
.balance-card .stat-label, .balance-card .stat-hint { color: #d1e1ee; }
@media (max-width: 760px) {
  .account-stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .account-stats .stat-card:not(.balance-card) { padding: 11px 9px; }
  .account-stats .stat-value { font-size: clamp(13px, 4vw, 17px); overflow-wrap: anywhere; }
  .balance-card { grid-column: 1 / -1; padding: 18px; }
  .balance-card .stat-value { font-size: 28px; }
}
.in {
  color: #389e0d;
}
.out {
  color: #cf1322;
}
.pager {
  margin-top: 12px;
  display: flex;
  justify-content: flex-end;
}
</style>
