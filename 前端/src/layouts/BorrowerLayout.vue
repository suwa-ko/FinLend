<script setup>
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AndroidBorrowerShell from '@/layouts/AndroidBorrowerShell.vue'
import BrandIcon from '@/components/BrandIcon.vue'
import { useSessionStore } from '@/stores/session'
import { useMessageStore } from '@/stores/message'
import { maskPhone } from '@/utils/format'
import { isAndroid } from '@/utils/client'

const session = useSessionStore()
const messageStore = useMessageStore()
const route = useRoute()
const router = useRouter()

const activeMenu = computed(() => {
  if (route.path.startsWith('/products')) return '/products'
  if (route.path.startsWith('/applications') || route.path.startsWith('/repayment')) return '/applications'
  if (route.path.startsWith('/account')) return '/account'
  if (route.path.startsWith('/messages')) return '/messages'
  if (route.path.startsWith('/profile')) return '/profile'
  return route.path
})

async function handleLogout() {
  await session.logout()
  ElMessage.success('已退出登录')
  router.replace('/login')
}

onMounted(() => {
  if (!session.profile) session.fetchProfile()
  messageStore.startPolling(30000)
})

onBeforeUnmount(() => {
  messageStore.stopPolling()
})
</script>

<template>
  <AndroidBorrowerShell v-if="isAndroid" :unread="messageStore.unread">
    <slot />
  </AndroidBorrowerShell>
  <el-container v-else class="workspace-shell borrower-shell">
    <el-header class="topbar">
      <div class="brand">
        <BrandIcon />
        <span class="logo">FinLend</span>
        <span class="tag">借款人端</span>
      </div>
      <div class="topbar-right">
        <el-badge :value="messageStore.unread" :hidden="!messageStore.hasUnread" :max="99">
          <el-button text @click="router.push('/messages')">消息</el-button>
        </el-badge>
        <el-divider direction="vertical" />
        <span class="who">
          {{ session.displayName }}
          <span class="muted">（{{ maskPhone(session.profile?.phone) }}）</span>
        </span>
        <el-tag v-if="session.isVerified" type="success" size="small" effect="plain">已模拟实名</el-tag>
        <el-tag v-else type="warning" size="small" effect="plain">未实名</el-tag>
        <el-button text @click="handleLogout">退出</el-button>
      </div>
    </el-header>

    <el-container>
      <el-aside width="196px" class="side workspace-side">
        <el-menu :default-active="activeMenu" router>
          <el-menu-item index="/products">贷款产品</el-menu-item>
          <el-menu-item index="/applications">我的申请</el-menu-item>
          <el-menu-item index="/account">我的账户</el-menu-item>
          <el-menu-item index="/messages">站内消息</el-menu-item>
          <el-menu-item index="/profile">资料与实名</el-menu-item>
        </el-menu>
        <div class="side-foot muted">
          <div>课程演示平台</div>
          <div>所有身份与资金均为虚构</div>
        </div>
      </el-aside>

      <el-main class="workspace-content borrower-content">
        <slot />
      </el-main>
    </el-container>
    <nav class="mobile-nav" aria-label="借款人导航">
      <router-link v-for="[path, label] in [
        ['/products', '产品'], ['/applications', '申请'], ['/account', '账户'],
        ['/messages', '消息'], ['/profile', '资料']
      ]" :key="path" :to="path" :aria-current="activeMenu === path ? 'page' : undefined">
        {{ label }}
        <span v-if="path === '/messages' && messageStore.hasUnread" class="mobile-unread">
          {{ Math.min(messageStore.unread, 99) }}
        </span>
      </router-link>
    </nav>
  </el-container>
</template>

<style scoped>
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border-bottom: 1px solid var(--finlend-border);
  height: 62px;
  position: sticky;
  top: 0;
  z-index: 21;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
}
.logo {
  font-size: 18px;
  font-weight: 700;
  color: var(--finlend-primary);
}
.tag {
  font-size: 12px;
  color: var(--finlend-muted);
  border: 1px solid var(--finlend-border);
  border-radius: 4px;
  padding: 1px 6px;
}
.topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
}
.who {
  font-size: 13px;
}
.side {
  background: #fff;
  border-right: 1px solid var(--finlend-border);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
.side-foot {
  padding: 16px;
  font-size: 11px;
  line-height: 1.7;
}
.mobile-nav {
  position: fixed;
  inset: auto 0 0;
  display: none;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  background: #fff;
  border-top: 1px solid var(--finlend-border);
  padding-bottom: env(safe-area-inset-bottom);
  z-index: 20;
}
.mobile-nav a {
  text-decoration: none;
  color: var(--finlend-muted);
  text-align: center;
  padding: 16px 0;
  font-weight: 600;
}
.mobile-nav a[aria-current='page'] {
  color: var(--finlend-primary);
  background: var(--finlend-tint);
}
.mobile-unread {
  color: #b42318;
  font-size: 11px;
}
@media (max-width: 760px) {
  .side, .who, .topbar-right :deep(.el-divider), .topbar-right :deep(.el-badge) { display: none; }
  .mobile-nav { display: grid; }
  .topbar { padding: 0 14px; height: 56px; }
  .brand, .topbar-right { gap: 4px; }
  .topbar-right :deep(.el-button + .el-button) { margin-left: 0; }
  .borrower-content { padding-bottom: calc(76px + env(safe-area-inset-bottom)); }
}
@media (max-width: 380px) {
  .tag { display: none; }
}
</style>
