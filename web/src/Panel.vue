<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { NButton, NCard, NDivider, NSpace, NTabPane, NTabs, NTag, useMessage } from 'naive-ui'
import { invoke, isHostReady, onHostEvent, onHostReady } from './host/bridge'
import AssetList from './AssetList.vue'
import Generate from './Generate.vue'
import LoginGate from './LoginGate.vue'

interface Capabilities {
  version: string
  backend: string
  region: string
  maxVersion: string | null
  actions: string[]
  mutating: string[]
  events: string[]
  features: Record<string, unknown>
}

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
const activeTab = ref<'assets' | 'generate' | 'overview'>('assets')
// M3c：面板先过登录门。authReady 之前不挂资产页——否则用户先看到一堆
// E_STUDIO_UNAVAILABLE，再去猜要登录。
const authReady = ref(false)
const authChecking = ref(false)

const version = ref('M1')
let degradeTimer: ReturnType<typeof setTimeout> | undefined

// 握手超时（不是"还没好"，而是"不会好了"）：给一条自救路径而不是干等。
const DEGRADE_MS = 8000

const paidActionCount = computed(() => {
  const value = caps.value?.features?.paidActions
  return Array.isArray(value) ? value.length : 0
})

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
    version.value = data.version
    lastError.value = ''
  } catch (err) {
    lastError.value = describe(err)
  } finally {
    loading.value = false
  }
}

/** 面板打开时先问一次登录态：已登录就直接给资产页，未登录显示登录门。 */
async function checkAuth() {
  authChecking.value = true
  try {
    const data = await invoke<{ stage?: string; region?: string }>('auth.state')
    authReady.value = data?.stage === 'logged_in'
    if (authReady.value && data.region) liveRegion.value = data.region
  } catch (err) {
    // 登录态查不到不等于面板坏了：让登录门把真实原因显示出来（可能是
    // 解释器没配、CDP 没起），比在这里吞掉有用。
    authReady.value = false
    lastError.value = describe(err)
  } finally {
    authChecking.value = false
  }
}

function onLoggedIn(region: string) {
  authReady.value = true
  if (region) liveRegion.value = region
  activeTab.value = 'assets'
  message.success('已连接 Tripo Studio')
}

/** 会话过期（资产页报 E_NOT_LOGGED_IN）时退回登录门，而不是让用户自己猜。 */
function onNeedLogin() {
  authReady.value = false
  activeTab.value = 'assets'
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
  <div class="panel">
    <header class="panel__head">
      <div class="panel__brand">
        <span class="dot" :class="ready ? 'dot--ok' : 'dot--wait'" />
        <span class="panel__name">TripoMaxAI</span>
        <n-tag size="small" :bordered="false" :type="ready ? 'success' : 'warning'">
          {{ ready ? '宿主已连接' : degraded ? '握手失败' : '等待握手' }}
        </n-tag>
      </div>
      <n-tag size="small" :bordered="false">{{ version }}</n-tag>
    </header>

    <div v-if="degraded" class="degrade">
      <p class="degrade__title">宿主没有响应（8 秒内未完成握手）</p>
      <p class="degrade__body">
        通常是前端产物缺失、页面脚本报错，或面板被重复创建。先重载本页；仍失败则到「概览」看诊断信息。
      </p>
      <n-space :size="6">
        <n-button size="tiny" type="primary" @click="reloadPanel">重载面板</n-button>
        <n-button size="tiny" @click="activeTab = 'overview'">看诊断信息</n-button>
      </n-space>
    </div>

    <n-tabs v-model:value="activeTab" type="line" size="small" animated>
      <n-tab-pane name="assets" tab="资产">
        <!-- 登录门只挡资产页：概览页仍可看诊断，排查时不必先把登录走完。 -->
        <login-gate v-if="ready && !authReady" @ready="onLoggedIn" />
        <asset-list
          v-else-if="authReady"
          @region="liveRegion = $event"
          @need-login="onNeedLogin"
        />
        <p v-else class="panel__muted">
          {{ authChecking ? '正在检查登录状态…' : '等待宿主握手…' }}
        </p>
      </n-tab-pane>

      <n-tab-pane name="generate" tab="生成">
        <!-- 生成与资产共用登录态：未登录先过登录门，别让人填完提示词才发现没登录。 -->
        <login-gate v-if="ready && !authReady" @ready="onLoggedIn" />
        <generate
          v-else-if="authReady"
          @region="liveRegion = $event"
          @need-login="onNeedLogin"
        />
        <p v-else class="panel__muted">
          {{ authChecking ? '正在检查登录状态…' : '等待宿主握手…' }}
        </p>
      </n-tab-pane>

      <n-tab-pane name="overview" tab="概览">
        <n-card size="small" class="panel__card">
          <div class="kv">
            <span class="kv__k">后端</span>
            <span class="kv__v">{{ caps?.backend ?? '—' }}</span>
          </div>
          <div class="kv">
            <span class="kv__k">区域</span>
            <span class="kv__v">{{ liveRegion || caps?.region || '—' }}</span>
          </div>
          <div class="kv">
            <span class="kv__k">Max 版本</span>
            <span class="kv__v">{{ caps?.maxVersion ?? '—' }}</span>
          </div>
          <div class="kv">
            <span class="kv__k">往返</span>
            <span class="kv__v">{{ pingMs === null ? '—' : `${pingMs} ms` }}</span>
          </div>
          <div class="kv">
            <span class="kv__k">付费 action</span>
            <span class="kv__v">{{ paidActionCount }} 个</span>
          </div>
        </n-card>

        <n-space :size="8" class="panel__actions">
          <n-button size="small" type="primary" :loading="loading" :disabled="!ready" @click="ping">
            Ping 宿主
          </n-button>
          <n-button size="small" :loading="loading" :disabled="!ready" @click="loadCapabilities">
            刷新能力表
          </n-button>
        </n-space>

        <p v-if="lastError" class="panel__error">{{ lastError }}</p>

        <n-divider style="margin: 12px 0" />

        <section class="panel__section">
          <h3 class="panel__h3">可用 action</h3>
          <n-space :size="4">
            <n-tag v-for="action in caps?.actions ?? []" :key="action" size="small" :bordered="false">
              {{ action }}
            </n-tag>
            <span v-if="!caps" class="panel__muted">握手后加载</span>
          </n-space>
        </section>

        <section v-if="events.length" class="panel__section">
          <h3 class="panel__h3">事件</h3>
          <pre class="panel__log">{{ events.join('\n') }}</pre>
        </section>
      </n-tab-pane>
    </n-tabs>

    <footer class="panel__foot">
      M3 登录 / 资产导出 / 文生模型 · auroraview 容器 + Studio 数据层
    </footer>
  </div>
</template>

<style scoped>
.panel {
  padding: 12px 14px 16px;
  font-size: 13px;
  color: #1f2329;
  min-height: 100vh;
  box-sizing: border-box;
  background: #f7f8fa;
  display: flex;
  flex-direction: column;
}

.panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.panel__brand {
  display: flex;
  align-items: center;
  gap: 6px;
}

.panel__name {
  font-weight: 600;
  letter-spacing: 0.2px;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}

.dot--ok {
  background: #18a058;
}

.dot--wait {
  background: #f0a020;
}

.degrade {
  border: 1px solid #f0d8a8;
  background: #fffaf0;
  border-radius: 6px;
  padding: 8px 10px;
  margin-bottom: 8px;
}

.degrade__title {
  margin: 0 0 4px;
  font-size: 12px;
  font-weight: 500;
  color: #8a5a00;
}

.degrade__body {
  margin: 0 0 6px;
  font-size: 12px;
  line-height: 1.6;
  color: #7a5a1a;
}

.panel__card {
  margin-bottom: 10px;
}

.kv {
  display: flex;
  justify-content: space-between;
  line-height: 22px;
}

.kv__k {
  color: #6b7280;
}

.kv__v {
  font-variant-numeric: tabular-nums;
}

.panel__actions {
  margin-top: 4px;
}

.panel__error {
  margin: 10px 0 0;
  padding: 6px 8px;
  border-radius: 4px;
  background: #fff1f0;
  color: #c0392b;
  font-size: 12px;
  word-break: break-all;
}

.panel__section {
  margin-bottom: 10px;
}

.panel__h3 {
  margin: 0 0 6px;
  font-size: 12px;
  font-weight: 500;
  color: #6b7280;
}

.panel__muted {
  color: #9aa1ab;
  font-size: 12px;
}

.panel__log {
  margin: 0;
  padding: 8px;
  border-radius: 4px;
  background: #fff;
  font-size: 11px;
  line-height: 16px;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 120px;
  overflow: auto;
}

.panel__foot {
  margin-top: auto;
  padding-top: 12px;
  font-size: 11px;
  color: #9aa1ab;
}
</style>
