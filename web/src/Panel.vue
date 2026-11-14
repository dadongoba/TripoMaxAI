<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { NButton, NCard, NDivider, NSpace, NTag, useMessage } from 'naive-ui'
import { invoke, isHostReady, onHostEvent, onHostReady } from './host/bridge'

interface Capabilities {
  version: string
  backend: string
  region: string
  maxVersion: string | null
  actions: string[]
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
const loading = ref(false)
const caps = ref<Capabilities | null>(null)
const pingMs = ref<number | null>(null)
const lastError = ref<string>('')
const events = ref<string[]>([])
const disposers: Array<() => void> = []

const version = ref('M0')

async function loadCapabilities() {
  loading.value = true
  try {
    const data = await invoke<Capabilities>('app.capabilities')
    caps.value = data
    version.value = data.version
    lastError.value = ''
  } catch (err) {
    lastError.value = err instanceof Error ? `${(err as any).code ?? 'E_INTERNAL'} · ${err.message}` : String(err)
  } finally {
    loading.value = false
  }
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
    lastError.value = err instanceof Error ? `${(err as any).code ?? 'E_INTERNAL'} · ${err.message}` : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  disposers.push(
    onHostReady(() => {
      ready.value = true
      void loadCapabilities()
    }),
  )
  disposers.push(
    onHostEvent('host.notice', (payload) => {
      events.value = [`notice · ${JSON.stringify(payload)}`, ...events.value].slice(0, 8)
    }),
  )
  if (ready.value) void loadCapabilities()
})

onUnmounted(() => {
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
          {{ ready ? '宿主已连接' : '等待握手' }}
        </n-tag>
      </div>
      <n-tag size="small" :bordered="false">{{ version }}</n-tag>
    </header>

    <n-card size="small" class="panel__card">
      <div class="kv">
        <span class="kv__k">后端</span>
        <span class="kv__v">{{ caps?.backend ?? '—' }}</span>
      </div>
      <div class="kv">
        <span class="kv__k">区域</span>
        <span class="kv__v">{{ caps?.region ?? '—' }}</span>
      </div>
      <div class="kv">
        <span class="kv__k">Max 版本</span>
        <span class="kv__v">{{ caps?.maxVersion ?? '—' }}</span>
      </div>
      <div class="kv">
        <span class="kv__k">往返</span>
        <span class="kv__v">{{ pingMs === null ? '—' : `${pingMs} ms` }}</span>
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

    <footer class="panel__foot">
      M0 骨架 · 自建前端 / auroraview 容器 / Studio 数据层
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
}

.panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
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
