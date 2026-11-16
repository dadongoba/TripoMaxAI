<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useMessage } from 'naive-ui'
import { invoke, isHostReady, onHostEvent, onHostReady } from './host/bridge'
import StudioShell from './studio/StudioShell.vue'
import type { Capabilities } from './studio/types'
import { loadMode, saveMode, type WorkbenchModeKey } from './studio/modes'

/** 面板状态机保持不变：握手 → 能力表 → 登录态 → 工作台。
 *  UI 换成官网工作台 1:1 外壳（docs/R1-UI-REPLICA.md），业务 action 一个没改。 */

interface PingResult {
  pong: boolean
  hostTime: string
  python: string
  thread: string
}

const message = useMessage()
const ready = ref(isHostReady())
const degraded = ref(false)
const loading = ref(false)
const caps = ref<Capabilities | null>(null)
const pingMs = ref<number | null>(null)
const lastError = ref('')
// 数据层实际用的区域（由资产列表回报）；优先于 capabilities 里的配置值。
const liveRegion = ref('')
const events = ref<string[]>([])
const disposers: Array<() => void> = []
const authReady = ref(false)
const authChecking = ref(false)
const version = ref('R1')
// 工作台模式（区域 × 通道）只是 UI 声明；真正的 region / transport 由宿主决定。
const activeMode = ref<WorkbenchModeKey>(loadMode())
function setMode(key: WorkbenchModeKey) {
  activeMode.value = key
  saveMode(key)
}

let degradeTimer: ReturnType<typeof setTimeout> | undefined
const DEGRADE_MS = 8000

function reloadPanel() {
  window.location.reload()
}

function markReady() {
  ready.value = true
  degraded.value = false
  if (degradeTimer) clearTimeout(degradeTimer)
}

function describe(err: unknown): string {
  const e = err as { code?: string; message?: string }
  const code = e?.code ?? 'E_INTERNAL'
  if (code === 'E_BRIDGE_MISSING') return 'E_BRIDGE_MISSING · 宿主桥未就绪，刷新面板重试'
  return `${code} · ${e?.message ?? String(err)}`
}

async function loadCapabilities() {
  loading.value = true
  try {
    const data = await invoke<Capabilities>('app.capabilities')
    caps.value = data
    version.value = data.version || version.value
    lastError.value = ''
  } catch (err) {
    lastError.value = describe(err)
  } finally {
    loading.value = false
  }
}

/** 面板打开时先问一次登录态：已登录直接进工作台，未登录显示登录门。 */
async function checkAuth() {
  authChecking.value = true
  try {
    const data = await invoke<{ stage?: string; region?: string }>('auth.state')
    authReady.value = data?.stage === 'logged_in'
    if (authReady.value && data.region) liveRegion.value = data.region
  } catch (err) {
    // 登录态查不到不等于面板坏了：登录门会把真实原因显示出来。
    authReady.value = false
    lastError.value = describe(err)
  } finally {
    authChecking.value = false
  }
}

function onLoggedIn(region: string) {
  authReady.value = true
  if (region) liveRegion.value = region
  // 顶栏状态圆点已表达连接态；不再弹全屏 toast（顶栏收窄后会飘到宿主视口 / 遮住 LOGO）。
  // 其它 message（app.ping、导出结果）仍走原生通知位置。
}

function onNeedLogin() {
  authReady.value = false
}

async function ping() {
  loading.value = true
  const started = performance.now()
  try {
    const res = await invoke<PingResult>('app.ping')
    pingMs.value = Math.round(performance.now() - started)
    lastError.value = ''
    message.success(`pong · ${pingMs.value}ms · ${res.thread}`)
  } catch (err) {
    lastError.value = describe(err)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  disposers.push(
    onHostReady(() => {
      markReady()
      void loadCapabilities()
      void checkAuth()
    }),
  )
  disposers.push(
    onHostEvent('job.result', (payload) => {
      const msg = payload as { action?: string; data?: { items?: unknown[] } }
      if (msg?.action !== 'assets.list') return
      events.value = [
        `job.result · ${msg.action} · ${(msg.data?.items ?? []).length} 条`,
        ...events.value,
      ].slice(0, 8)
    }),
  )
  disposers.push(
    onHostEvent('job.error', (payload) => {
      const msg = payload as { action?: string; error?: { code?: string } }
      events.value = [`job.error · ${msg?.action} · ${msg?.error?.code}`, ...events.value].slice(0, 8)
    }),
  )
  disposers.push(
    onHostEvent('app.notice', (payload) => {
      events.value = [`notice · ${JSON.stringify(payload)}`, ...events.value].slice(0, 8)
    }),
  )
  if (ready.value) {
    void loadCapabilities()
    void checkAuth()
  } else {
    degradeTimer = setTimeout(() => {
      if (!ready.value) degraded.value = true
    }, DEGRADE_MS)
  }
})

onUnmounted(() => {
  if (degradeTimer) clearTimeout(degradeTimer)
  for (const dispose of disposers) dispose()
})
</script>

<template>
  <studio-shell
    :ready="ready"
    :degraded="degraded"
    :auth-ready="authReady"
    :auth-checking="authChecking"
    :caps="caps"
    :live-region="liveRegion"
    :ping-ms="pingMs"
    :events="events"
    :last-error="lastError"
    :version="version"
    :loading="loading"
    :mode="activeMode"
    @mode="setMode"
    @logged-in="onLoggedIn"
    @region="liveRegion = $event"
    @need-login="onNeedLogin"
    @ping="ping"
    @refresh="loadCapabilities"
    @reload="reloadPanel"
  />
</template>
