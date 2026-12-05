<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Bell, Coin, Document, User, Wallet } from '@element-plus/icons-vue'
import BrandIcon from '@/components/BrandIcon.vue'

defineProps({
  unread: { type: Number, required: true }
})

const route = useRoute()
const router = useRouter()
const tabs = [
  { path: '/products', label: '借款', icon: Coin },
  { path: '/applications', label: '申请', icon: Document },
  { path: '/account', label: '账户', icon: Wallet },
  { path: '/profile', label: '我的', icon: User }
]
const backTargets = { applicationDetail: '/applications', repayment: '/applications', messages: '/products' }
const fallback = computed(() => backTargets[route.name])
const selectedTab = computed(() => tabs.find(({ path }) => route.path === path || route.path.startsWith(path + '/')))
const onProducts = computed(() => selectedTab.value?.path === '/products')
const title = computed(() => {
  if (onProducts.value) return 'FinLend'
  if (route.name === 'profile') return '我的'
  if (route.name === 'messages') return '消息'
  return route.meta.title
})

function goBack() {
  const previous = router.options.history.state.back
  if (previous && router.resolve(previous).meta.layout === 'borrower') router.back()
  else router.replace(fallback.value)
}
</script>

<template>
  <div class="app-shell">
    <header class="app-bar" :class="{ 'app-bar-inner': fallback }">
      <button v-if="fallback" type="button" class="app-icon-button" aria-label="返回" @click="goBack">
        <el-icon :size="23" aria-hidden="true"><ArrowLeft /></el-icon>
      </button>
      <div class="app-bar-brand">
        <BrandIcon v-if="onProducts" />
        <h1>{{ title }}</h1>
      </div>
      <router-link
        v-if="!fallback"
        class="app-icon-button app-inbox"
        to="/messages"
        :aria-label="unread ? `消息，${unread} 条未读` : '消息'"
      >
        <el-icon :size="24" aria-hidden="true"><Bell /></el-icon>
        <span v-if="unread" class="app-unread" aria-hidden="true">{{ unread > 99 ? '99+' : unread }}</span>
      </router-link>
    </header>

    <main class="app-main" :class="{ 'app-main-inner': fallback }">
      <slot />
    </main>

    <nav v-if="!fallback" class="app-tab-bar" aria-label="App 主导航">
      <router-link
        v-for="tab in tabs"
        :key="tab.path"
        :to="tab.path"
        :aria-current="selectedTab === tab ? 'page' : undefined"
        :class="{ selected: selectedTab === tab }"
      >
        <span class="app-tab-icon">
          <el-icon :size="23" aria-hidden="true"><component :is="tab.icon" /></el-icon>
        </span>
        {{ tab.label }}
      </router-link>
    </nav>
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100vh;
  min-height: 100dvh;
}
.app-bar {
  position: sticky;
  z-index: 21;
  top: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 60px;
  padding: 4px 16px;
  background: #fff;
  border-bottom: 1px solid var(--finlend-border);
}
.app-bar-brand {
  display: flex;
  align-items: center;
  gap: 10px;
}
.app-bar-brand h1 {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
}
.app-bar-inner {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr) 48px;
  padding-inline: 8px;
}
.app-bar-inner .app-bar-brand { justify-content: center; }
.app-icon-button {
  display: grid;
  place-items: center;
  position: relative;
  width: 48px;
  height: 48px;
  color: var(--finlend-text);
  background: transparent;
  border: 0;
  border-radius: 50%;
  text-decoration: none;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.app-icon-button:active { background: var(--finlend-tint); }
.app-unread {
  position: absolute;
  top: 4px;
  right: 2px;
  min-width: 17px;
  padding: 0 4px;
  background: #be2f41;
  color: #fff;
  border: 2px solid #fff;
  border-radius: 10px;
  font-size: 10px;
  line-height: 14px;
  text-align: center;
}
.app-main {
  width: 100%;
  max-width: 700px;
  margin-inline: auto;
  padding: 20px 16px calc(84px + env(safe-area-inset-bottom));
}
.app-main-inner { padding-bottom: 24px; }
.app-tab-bar {
  position: fixed;
  z-index: 20;
  right: 0;
  bottom: 0;
  left: 0;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  padding: 4px 12px env(safe-area-inset-bottom);
  padding-inline: max(12px, (100vw - 624px) / 2);
  background: #fff;
  border-top: 1px solid var(--finlend-border);
  box-shadow: 0 -5px 16px #1a325c0c;
}
.app-tab-bar a {
  display: flex;
  align-items: center;
  flex-direction: column;
  justify-content: center;
  gap: 2px;
  min-height: 61px;
  color: var(--finlend-muted);
  font-size: 12px;
  text-decoration: none;
  -webkit-tap-highlight-color: transparent;
}
.app-tab-icon {
  display: grid;
  place-items: center;
  width: 56px;
  height: 32px;
  border-radius: 18px;
}
.app-tab-bar .selected {
  color: var(--finlend-primary);
  font-weight: 700;
}
.app-tab-bar .selected .app-tab-icon,
.app-tab-bar a:active .app-tab-icon { background: var(--finlend-tint); }
:is(.app-icon-button, .app-tab-bar a):focus-visible {
  outline: 2px solid var(--finlend-primary);
  outline-offset: -2px;
}
</style>
