import { createApp } from 'vue'
import App from './App.vue'
import { announceReady, installHostHooks } from './host/bridge'
import './style.css'
// 工作台 1:1 复刻：官网色板 / 五区布局 / 官方图标（后加载以覆盖基础样式）。
import './studio/tokens.css'
import './studio/icons.css'

// 顺序不可换：先回报 /ready 让 Python 开始 bind，再挂载应用。
announceReady()
installHostHooks()
createApp(App).mount('#app')
