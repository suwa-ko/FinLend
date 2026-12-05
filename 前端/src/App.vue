<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import BorrowerLayout from '@/layouts/BorrowerLayout.vue'

const route = useRoute()
const borrowerPage = computed(() => route.meta.layout === 'borrower')
</script>

<template>
  <BorrowerLayout v-if="borrowerPage">
    <router-view v-slot="{ Component }">
      <transition name="fade" mode="out-in">
        <component :is="Component" />
      </transition>
    </router-view>
  </BorrowerLayout>
  <router-view v-else v-slot="{ Component }">
    <transition name="fade" mode="out-in">
      <component :is="Component" />
    </transition>
  </router-view>
</template>

<style scoped>
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.15s ease;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
