<script setup lang="ts">
/** 资产库窄侧栏。2026-11-16 起不再有「历史记录 / 最近任务」页签：
 *  生成结果以资产库为唯一入口，3D 预览交给 3ds Max 视口。
 *  超时/未知结果的「接回」保留在 Generate.vue 的按需区块里（防二次扣费）。 */
import { computed, ref } from 'vue'
import AssetList from '../AssetList.vue'
import type { Capabilities, RightTab } from './types'
import { getMode, type WorkbenchModeKey } from './modes'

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
  mode: WorkbenchModeKey
}>()
const emit = defineEmits<{
  (e: 'update:tab', value: RightTab): void
  (e: 'update:open', value: boolean): void
  (e: 'region', value: string): void
  (e: 'need-login'): void
  (e: 'ping'): void
  (e: 'refresh'): void
}>()

const ownerView = ref<'grid' | 'favorite'>('grid')
const filterOpen = ref(false)
const modeInfo = computed(() => getMode(props.mode))
const modeDelta = computed(() => {
  const added = modeInfo.value.add.length
  const removed = modeInfo.value.remove.length
  return added || removed ? `需增 ${added} 项 / 减 ${removed} 项` : '外壳与控件无需增减'
})
</script>

<template>
  <section class="ws-right ws-desk" :class="{ 'ws-right--open': open }" aria-label="资产库 / 属性">
    <div class="ws-desk__head">
      <div class="ws-desk__title" title="生成结果 · 资产库"><i class="i i--assets" /><span class="ws-desk__title-long">生成结果 · </span>资产库</div>
      <div class="ws-desk__hint">3D 预览请使用 3ds Max 视口 · 这里只负责生成、导出与导入</div>
      <button type="button" class="ws-desk__close" title="收起资产库（可用顶栏资产按钮重新展开）" @click="emit('update:open', false)">✕</button>
    </div>

    <div class="ws-right__tabs">
      <button type="button" class="ws-right__tab" :class="{ 'ws-right__tab--active': tab === 'assets' }" @click="emit('update:tab', 'assets')">
        <i class="i i--assets" />资产
      </button>
      <button type="button" class="ws-right__tab" :class="{ 'ws-right__tab--active': tab === 'properties' }" @click="emit('update:tab', 'properties')">
        <i class="i i--properties" />属性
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

    <div v-else class="ws-right__pane ws-diag">
      <div class="ws-diag__card"><span class="ws-kv__k">工作台模式</span><span class="ws-kv__v">{{ modeInfo.label }}</span></div>
      <div class="ws-diag__card"><span class="ws-kv__k">通道 / 区域</span><span class="ws-kv__v">{{ modeInfo.channel === 'studio' ? 'Studio' : 'API' }} · {{ modeInfo.region === 'cn' ? '国内' : '国外' }}</span></div>
      <div class="ws-diag__card"><span class="ws-kv__k">接线状态</span><span class="ws-kv__v" :data-state="modeInfo.readiness">{{ modeInfo.readinessLabel }}</span></div>
      <div class="ws-diag__card ws-diag__wide ws-diag__kv"><span class="ws-kv__k">端点</span><span class="ws-kv__v ws-kv__v--wrap">{{ modeInfo.host }}</span></div>
      <div class="ws-diag__card ws-diag__wide ws-diag__kv"><span class="ws-kv__k">鉴权</span><span class="ws-kv__v ws-kv__v--wrap">{{ modeInfo.auth }}</span></div>
      <div class="ws-diag__card"><span class="ws-kv__k">后端</span><span class="ws-kv__v">{{ caps?.backend ?? '—' }}</span></div>
      <div class="ws-diag__card"><span class="ws-kv__k">区域</span><span class="ws-kv__v">{{ liveRegion || caps?.region || '—' }}</span></div>
      <div class="ws-diag__card"><span class="ws-kv__k">Max 版本</span><span class="ws-kv__v">{{ caps?.maxVersion ?? '—' }}</span></div>
      <div class="ws-diag__card"><span class="ws-kv__k">往返</span><span class="ws-kv__v">{{ pingMs === null ? '—' : `${pingMs} ms` }}</span></div>
      <div class="ws-diag__card"><span class="ws-kv__k">面板版本</span><span class="ws-kv__v">{{ caps?.version ?? '—' }}</span></div>
      <div class="ws-diag__wide ws-inline-actions">
        <button type="button" class="ws-btn ws-btn--ghost" style="width: auto" :disabled="!ready || loading" @click="emit('ping')">Ping 宿主</button>
        <button type="button" class="ws-btn ws-btn--ghost" style="width: auto" :disabled="!ready || loading" @click="emit('refresh')">刷新能力表</button>
      </div>
      <div class="ws-diag__wide">
        <div class="ws-divider" />
        <p class="ws-section__title">可用 action（{{ caps?.actions?.length ?? 0 }}）</p>
        <div class="ws-chips">
          <span v-for="action in caps?.actions ?? []" :key="action" class="ws-chip" style="cursor: default">{{ action }}</span>
          <span v-if="!caps" class="ws-note">握手后加载</span>
        </div>
      </div>
      <div v-if="lastError" class="ws-diag__wide ws-error">
        <p class="ws-error__code">最近错误</p><p class="ws-error__msg">{{ lastError }}</p>
      </div>
      <div v-if="events.length" class="ws-diag__wide ws-section">
        <p class="ws-section__title">事件</p>
        <p v-for="(line, i) in events" :key="i" class="ws-note" style="margin: 0">{{ line }}</p>
      </div>
      <div class="ws-diag__wide ws-diag__fill">
        <p class="ws-section__title"><i class="i i--cube" />当前模式 · {{ modeDelta }}</p>
        <p class="ws-note">{{ modeInfo.note }}</p>
        <p v-if="modeInfo.add.length" class="ws-note">需增加：{{ modeInfo.add.join('；') }}。</p>
        <p v-if="modeInfo.remove.length" class="ws-note">需减少/禁用：{{ modeInfo.remove.join('；') }}。</p>
        <p class="ws-note">四模式共用顶栏 / 图标栏 / 任务面板 / 资产库四区外壳；切换只改界面声明，不调用任何 action。</p>
      </div>
      <div class="ws-diag__wide ws-diag__fill">
        <p class="ws-section__title"><i class="i i--cube" />R1 面板边界</p>
        <p class="ws-note">
          · 3D 预览由 3ds Max 视口承担，本面板不渲染模型。<br />
          · 生成结果以资产库为唯一入口，不再提供常驻「最近任务」列表。<br />
          · 命令契约沿用 UI-INTEGRATION.md §7 白名单，不新增私有 API、不改 Python 侧。<br />
          · 生成 / 导出为付费动作：必须用户点确认，失败不自动重试；超时任务只接回不重提。
        </p>
      </div>
    </div>
  </section>
</template>
