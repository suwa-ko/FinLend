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

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
async function start() {
  if (isAndroid) await useSessionStore(pinia).restore()
  app.use(createAppRouter())
  app.use(ElementPlus, { locale: zhCn })
  app.mount('#app')
}
start()
