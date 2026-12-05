<script setup>
import brandIcon from '@/assets/finlend-icon.png?inline'

defineProps({
  size: { type: Number, default: 32 }
})
</script>

<template>
  <img :src="brandIcon" :width="size" :height="size" class="brand-icon" alt="" />
</template>

<style scoped>
.brand-icon {
  display: block;
  flex: none;
  border-radius: 22%;
}
</style>
