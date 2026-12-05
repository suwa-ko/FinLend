import { onBeforeUnmount, onMounted, ref } from 'vue'

export function useCompactLayout() {
  const viewport = window.matchMedia('(max-width: 760px)')
  const compact = ref(viewport.matches)
  const sync = () => { compact.value = viewport.matches }
  onMounted(() => viewport.addEventListener('change', sync))
  onBeforeUnmount(() => viewport.removeEventListener('change', sync))
  return compact
}
