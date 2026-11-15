<script setup lang="ts">
import { ref, watch } from 'vue'
import AssetList from '../AssetList.vue'
import { invoke } from '../host/bridge'
import type { Capabilities, RightTab } from './types'

const props = defineProps<{
  tab: RightTab
  open: boolean
  ready: boolean
  authReady: boolean
  caps: Capabilities | null
  liveRegion: string
  pingMs: number | null
  events: string[]
  lastError: string
  loading: boolean
}>()
const emit = defineEmits<{
  (e: 'update:tab', value: RightTab): void
  (e: 'update:open', value: boolean): void
  (e: 'region', value: string): void
  (e: 'need-login'): void
  (e: 'ping'): void
  (e: 'refresh'): void
}>()

interface JobRow { localJobId: string; stage: string; prompt: string; modelVersion: string }
const jobs = ref<JobRow[]>([])
const jobsLoading = ref(false)
const jobsError = ref('')
const ownerView = ref<'grid' | 'favorite'>('grid')
const filterOpen = ref(false)

const STAGE_LABEL: Record<string, string> = {
  queued: '排队中', running: '生成中', success: '已生成', failed: '失败',
  banned: '内容受限', expired: '已过期', cancelled: '已取消', submission_unknown: '提交结果未知',
}

async function loadJobs() {
  jobsLoading.value = true
  jobsError.value = ''
  try {
    const data = await invoke<{ jobs: JobRow[] }>('model.jobs')
    jobs.value = data.jobs ?? []
  } catch (err) {
    const e = err as { code?: string; message?: string }
    jobsError.value = `${e?.code ?? 'E_INTERNAL'} · ${e?.message ?? String(err)}`
  } finally {
    jobsLoading.value = false
  }
}

watch(() => props.tab, (tab) => {
  if (tab === 'history' && props.authReady && props.ready) void loadJobs()
}, { immediate: true })
</script>

<template>
  <aside class="ws-right" :class="{ 'ws-right--open': open }" aria-label="资产 / 属性 / 历史记录">
    <div class="ws-right__tabs">
      <button type="button" class="ws-right__tab" :class="{ 'ws-right__tab--active': tab === 'assets' }" @click="emit('update:tab', 'assets')">
        <i class="i i--assets" />资产
      </button>
      <button type="button" class="ws-right__tab" :class="{ 'ws-right__tab--active': tab === 'properties' }" @click="emit('update:tab', 'properties')">
        <i class="i i--properties" />属性
      </button>
      <button type="button" class="ws-right__tab" :class="{ 'ws-right__tab--active': tab === 'history' }" @click="emit('update:tab', 'history')">
        <i class="i i--time-past" />历史记录
      </button>
    </div>

    <div v-if="tab === 'assets'" class="ws-right__pane">
      <div class="ws-right__bar">
        <div style="display: flex; gap: 6px">
          <button type="button" class="ws-right__round" :class="{ 'ws-right__round--on': ownerView === 'grid' }" @click="ownerView = 'grid'"><i class="i i--menu" /></button>
          <button type="button" class="ws-right__round" :class="{ 'ws-right__round--on': ownerView === 'favorite' }" @click="ownerView = 'favorite'"><i class="i i--favorite" /></button>
          <button type="button" class="ws-right__round" :class="{ 'ws-right__round--on': filterOpen }" @click="filterOpen = !filterOpen"><i class="i i--filter" /></button>
        </div>
        <button type="button" class="ws-manage"><i class="i i--manage" />管理</button>
      </div>
      <div v-if="!authReady" class="ws-note">{{ ready ? '请先登录 Studio 会话。' : '等待宿主握手…' }}</div>
      <asset-list v-else @region="emit('region', $event)" @need-login="emit('need-login')" />
    </div>

    <div v-else-if="tab === 'properties'" class="ws-right__pane ws-diag">
      <div class="ws-kv"><span class="ws-kv__k">后端</span><span class="ws-kv__v">{{ caps?.backend ?? '—' }}</span></div>
      <div class="ws-kv"><span class="ws-kv__k">区域</span><span class="ws-kv__v">{{ liveRegion || caps?.region || '—' }}</span></div>
      <div class="ws-kv"><span class="ws-kv__k">Max 版本</span><span class="ws-kv__v">{{ caps?.maxVersion ?? '—' }}</span></div>
      <div class="ws-kv"><span class="ws-kv__k">往返</span><span class="ws-kv__v">{{ pingMs === null ? '—' : `${pingMs} ms` }}</span></div>
      <div class="ws-kv"><span class="ws-kv__k">面板版本</span><span class="ws-kv__v">{{ caps?.version ?? '—' }}</span></div>
      <div class="ws-inline-actions">
        <button type="button" class="ws-btn ws-btn--ghost" style="width: auto" :disabled="!ready || loading" @click="emit('ping')">Ping 宿主</button>
        <button type="button" class="ws-btn ws-btn--ghost" style="width: auto" :disabled="!ready || loading" @click="emit('refresh')">刷新能力表</button>
      </div>
      <div class="ws-divider" />
      <p class="ws-section__title">可用 action（{{ caps?.actions?.length ?? 0 }}）</p>
      <div class="ws-chips">
        <span v-for="action in caps?.actions ?? []" :key="action" class="ws-chip" style="cursor: default">{{ action }}</span>
        <span v-if="!caps" class="ws-note">握手后加载</span>
      </div>
      <div v-if="lastError" class="ws-error">
        <p class="ws-error__code">最近错误</p><p class="ws-error__msg">{{ lastError }}</p>
      </div>
      <div v-if="events.length" class="ws-section">
        <p class="ws-section__title">事件</p>
        <p v-for="(line, i) in events" :key="i" class="ws-note" style="margin: 0">{{ line }}</p>
      </div>
    </div>

    <div v-else class="ws-right__pane">
      <div class="ws-right__bar">
        <span class="ws-row__label">最近任务</span>
        <button type="button" class="ws-manage" :disabled="jobsLoading" @click="loadJobs"><i class="i i--restore" />刷新</button>
      </div>
      <p v-if="jobsLoading" class="ws-note">读取任务记录…</p>
      <div v-else-if="jobsError" class="ws-error"><p class="ws-error__code">读取失败</p><p class="ws-error__msg">{{ jobsError }}</p></div>
      <div v-else-if="!jobs.length" class="ws-ghost-list">
        <div v-for="n in 5" :key="n" class="ws-ghost-row">
          <span class="ws-ghost-bar" :style="{ width: (52 + (n % 3) * 12) + '%' }" />
          <span class="ws-ghost-bar ws-ghost-bar--short" />
        </div>
        <p class="ws-note" style="text-align: center; margin: 8px 0 0">还没有生成任务。</p>
      </div>
      <div v-else style="display: flex; flex-direction: column; gap: 6px">
        <div v-for="job in jobs" :key="job.localJobId" class="ws-dcc">
          <div style="flex: 1; min-width: 0">
            <div class="ws-row__label" style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap">{{ job.prompt || job.localJobId.slice(0, 8) }}</div>
            <div class="ws-row__value">{{ job.modelVersion || '—' }}</div>
          </div>
          <span class="ws-chip" style="cursor: default">{{ STAGE_LABEL[job.stage] ?? job.stage }}</span>
        </div>
      </div>
    </div>
  </aside>
</template>
