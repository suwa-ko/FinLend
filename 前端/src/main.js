import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import App from './App.vue'
import { createAppRouter } from './router'
import { isAndroid } from './utils/client'
import { useSessionStore } from './stores/session'
import './styles/main.css'
import './styles/android.css'

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
async function start() {
  if (isAndroid) {
    document.body.classList.add('android-app')
    await useSessionStore(pinia).restore()
  }
  const router = createAppRouter()
  app.use(router)
  app.use(ElementPlus, {
    locale: zhCn,
    ...(isAndroid ? { message: { placement: 'bottom', offset: 84, duration: 2000 } } : {})
  })
  app.mount('#app')
  if (isAndroid) {
    await router.isReady()
    window.FinLendStartup?.ready()
  }
}
start().catch(error => {
  if (isAndroid) window.FinLendStartup?.failed()
  else console.error(error)
})
