import { createApp } from 'vue'
import App from './App.vue'
import { announceReady, installHostHooks } from './host/bridge'
import './style.css'

// 顺序不可换：先回报 /ready 让 Python 开始 bind，再挂载应用。
announceReady()
installHostHooks()
createApp(App).mount('#app')
