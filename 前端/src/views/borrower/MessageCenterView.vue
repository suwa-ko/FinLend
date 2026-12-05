<script setup>
import { useCompactLayout } from '@/utils/compactLayout'
import { isAndroid } from '@/utils/client'
import { onMounted, reactive, ref } from 'vue'
import { messageApi } from '@/api'
import { useMessageStore } from '@/stores/message'
import { ApiError } from '@/utils/request'
import { idempotencyKey, releaseIdempotencyKey } from '@/utils/idempotency'
import { fmtDateTime } from '@/utils/format'
import ErrorState from '@/components/ErrorState.vue'
import EmptyState from '@/components/EmptyState.vue'

const messageStore = useMessageStore()
const compact = useCompactLayout()

const list = ref([])
const total = ref(0)
const page = reactive({ offset: 0, limit: 20 })
const loading = ref(false)
const loadError = ref('')

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const data = await messageApi.list({ offset: page.offset, limit: page.limit })
    list.value = data.items
    total.value = data.total
    await messageStore.refreshUnread()
  } catch (e) {
    loadError.value = e instanceof ApiError ? e.message : '消息加载失败'
  } finally {
    loading.value = false
  }
}

async function markRead(row) {
  if (row.is_read) return
  const scope = `MSG_READ_${row.id}`
  try {
    const { unread } = await messageApi.markRead(row.id, idempotencyKey(scope))
    releaseIdempotencyKey(scope)
    row.is_read = true
    messageStore.setUnread(unread)
  } catch (e) {
    if (e instanceof ApiError) loadError.value = e.message
  }
}

async function markAllRead() {
  const unreadItems = list.value.filter((m) => !m.is_read)
  for (const m of unreadItems) {
    // 逐条提交，避免一次失败影响全部
    // eslint-disable-next-line no-await-in-loop
    await markRead(m)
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
    <h2 v-if="!isAndroid" class="page-title">站内消息</h2>
    <p v-if="!isAndroid" class="page-desc">
      查看审批、放款、还款与逾期通知。
    </p>

    <div class="toolbar">
      <el-button @click="load">刷新列表</el-button>
      <el-button type="primary" plain @click="markAllRead">本页全部标为已读</el-button>
      <div class="spacer" />
      <span class="muted">未读 {{ messageStore.unread }} 条</span>
    </div>

    <ErrorState v-if="loadError" :message="loadError" @retry="load" />

    <template v-else>
      <div v-if="compact" v-loading="loading" class="panel compact-list">
        <article v-for="row in list" :key="row.id" class="compact-row">
          <div class="compact-row-head">
            <strong>{{ row.title }}</strong>
            <el-tag v-if="!row.is_read" size="small">未读</el-tag>
          </div>
          <p>{{ row.content }}</p>
          <div class="compact-row-head">
            <time class="compact-meta">{{ fmtDateTime(row.created_at) }}</time>
            <el-button v-if="!row.is_read" text type="primary" size="small" @click="markRead(row)">标为已读</el-button>
          </div>
        </article>
        <EmptyState v-if="!list.length" description="暂无消息" />
      </div>
      <el-table v-else v-loading="loading" :data="list" size="small" border :row-class-name="({ row }) => (row.is_read ? '' : 'unread-row')">
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag v-if="!row.is_read" type="danger" size="small" effect="dark">未读</el-tag>
            <span v-else class="muted">已读</span>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="标题" width="180" />
        <el-table-column prop="content" label="内容" min-width="260" />
        <el-table-column label="时间" width="150">
          <template #default="{ row }">{{ fmtDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110">
          <template #default="{ row }">
            <el-button v-if="!row.is_read" text type="primary" size="small" @click="markRead(row)">
              标为已读
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <EmptyState description="暂无消息" />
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
    </template>
  </div>
</template>

<style scoped>
.pager {
  margin-top: 12px;
  display: flex;
  justify-content: flex-end;
}
:deep(.unread-row) {
  background: #fffbe6;
}
</style>
