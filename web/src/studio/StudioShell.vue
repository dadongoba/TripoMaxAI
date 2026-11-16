<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useMessage } from 'naive-ui'
import LoginGate from '../LoginGate.vue'
import RailNav from './RailNav.vue'
import TaskPanel from './TaskPanel.vue'
import RightPanel from './RightPanel.vue'
import type { Capabilities, RightTab } from './types'
import DccDrawer from './DccDrawer.vue'
import { ONBOARD_ITEMS, TOP_NAV } from './catalog'
import { MODE_GROUPS, getMode, type WorkbenchModeKey } from './modes'

const props = defineProps<{
  ready: boolean
  degraded: boolean
  authReady: boolean
  authChecking: boolean
  caps: Capabilities | null
  liveRegion: string
  pingMs: number | null
  events: string[]
  lastError: string
  version: string
  loading: boolean
  mode: WorkbenchModeKey
}>()
const emit = defineEmits<{
  (e: 'logged-in', region: string): void
  (e: 'region', value: string): void
  (e: 'mode', value: WorkbenchModeKey): void
  (e: 'need-login'): void
  (e: 'ping'): void
  (e: 'refresh'): void
  (e: 'reload'): void
}>()

const message = useMessage()
const activeKey = ref('model')
const rightTab = ref<RightTab>('assets')
// 资产库是可关闭的窄抽屉：宽屏默认展开、窄停靠默认收起；跨断点按新模式重置开合。
const deskQuery = window.matchMedia('(min-width: 701px)')
const rightOpen = ref(deskQuery.matches)
const syncDesk = (e: MediaQueryListEvent) => { rightOpen.value = e.matches }
function setDeskOpen(value: boolean) { rightOpen.value = value }
function toggleDesk() { rightOpen.value = !rightOpen.value }
const drawerOpen = ref(false)
const showOnboard = ref(localStorage.getItem('tripo.ws.onboard.v1') !== 'done')

// 四模式切换：只改界面模式声明，不调用任何 action、不产生云端任务。
const modeOpen = ref(false)
const currentMode = computed(() => getMode(props.mode))
function pickMode(key: WorkbenchModeKey) {
  modeOpen.value = false
  if (key !== props.mode) emit('mode', key)
}
function onDocPointer(event: MouseEvent) {
  const target = event.target as HTMLElement | null
  if (!target?.closest('.ws-mode__btn, .ws-mode__pop')) modeOpen.value = false
}
function onDocKey(event: KeyboardEvent) {
  if (event.key === 'Escape') modeOpen.value = false
}

const bridgeStatus = computed(() =>
  props.ready ? '已连接 · 插件内置导入服务 60630' : '未连接 · 等待宿主握手',
)

function closeOnboard() {
  showOnboard.value = false
  localStorage.setItem('tripo.ws.onboard.v1', 'done')
}

// 中央 3D 视口已移除：看模型去 3ds Max，顶栏导航只负责切资产库 / 提示。
function onNav(label: string) {
  if (label === '资产' || label === '首页') {
    rightTab.value = 'assets'
    setDeskOpen(true)
  } else {
    message.info('活动页不在 R1 插件复刻范围内，请在官网查看')
  }
}

function onLoggedIn(region: string) {
  emit('logged-in', region)
}

function selectRail(key: string) {
  activeKey.value = key
}

onMounted(() => {
  deskQuery.addEventListener('change', syncDesk)
  document.addEventListener('click', onDocPointer)
  document.addEventListener('keydown', onDocKey)
})
onUnmounted(() => {
  deskQuery.removeEventListener('change', syncDesk)
  document.removeEventListener('click', onDocPointer)
  document.removeEventListener('keydown', onDocKey)
})
</script>

<template>
  <div class="ws-root" :class="{ 'ws-root--desk-open': rightOpen }">
    <!-- 顶栏 60px：与下方内容严格同宽；模式浮层挂在 topbar 上，避开 inner 的 overflow:hidden -->
    <header class="ws-topbar">
      <div class="ws-topbar__inner">
        <div class="ws-topbar__left">
          <div class="ws-logo"><i class="i i--generate" /><span class="ws-logo__word">Tripo</span></div>
          <div class="ws-sep" />
          <div class="ws-mode">
            <button
              type="button" class="ws-navbtn ws-navbtn--active ws-mode__btn"
              :aria-expanded="modeOpen" aria-haspopup="listbox"
              :title="`工作台模式切换 · 当前：${currentMode.label} · ${currentMode.readinessLabel}（${currentMode.host}）`"
              :aria-label="`切换工作台模式，当前为${currentMode.label}`"
              @click="modeOpen = !modeOpen"
            >
              {{ currentMode.label }} <i class="i i--caret ws-mode__caret" :class="{ 'ws-mode__caret--open': modeOpen }" />
            </button>
          </div>
          <span
            class="ws-mode__badge" :data-state="currentMode.readiness"
            :title="`${currentMode.label} · ${currentMode.readinessLabel} · ${currentMode.host}`"
          >{{ currentMode.statusShort }}</span>
          <div class="ws-sep ws-topbar__nav" />
          <div class="ws-topbar__nav ws-topbar__navlist">
            <button v-for="label in TOP_NAV" :key="label" type="button" class="ws-navbtn" @click="onNav(label)">{{ label }}</button>
          </div>
        </div>
        <div class="ws-topbar__right">
          <span class="ws-topbar__dot" :class="{ 'ws-topbar__dot--ok': ready && authReady }" :title="ready ? (authReady ? '已连接 Studio' : '未登录') : (degraded ? '握手失败' : '等待握手')">{{ ready && authReady ? '●' : '○' }}</span>
          <button type="button" class="ws-iconbtn ws-topbar__toggle" :class="{ 'ws-iconbtn--on': rightOpen }" :aria-pressed="rightOpen" :title="rightOpen ? '收起资产库' : '展开资产库'" aria-label="切换资产库" @click="toggleDesk"><i class="i i--assets" /></button>
          <button type="button" class="ws-iconbtn ws-topbar__help" title="帮助" @click="rightTab = 'properties'; rightOpen = true"><i class="i i--chat-question-b" /></button>
          <button type="button" class="ws-sendbtn" :class="{ 'ws-sendbtn--open': drawerOpen }" @click="drawerOpen = !drawerOpen">
            <i class="i i--switch" /><span class="ws-sendbtn__label">发送至 3D 软件</span>
          </button>
          <button type="button" class="ws-upgrade" title="请前往官网账户页升级"><i class="i i--rocket" />升级</button>
          <div class="ws-credit"><i class="i i--sack-dollar" />{{ version }}</div>
          <div class="ws-sep" />
          <span class="ws-status" :class="{ 'ws-status--ok': ready && authReady }">
            {{ ready ? (authReady ? '● 已连接 Studio' : '○ 未登录') : (degraded ? '○ 握手失败' : '○ 等待握手') }}
          </span>
        </div>
      </div>

      <!-- 四种模式：国内/国外 × Studio/API；共用同一套四区外壳 -->
      <div v-if="modeOpen" class="ws-mode__pop" role="listbox" aria-label="工作台模式">
        <div class="ws-mode__pophead"><span>工作台模式</span><span>当前：{{ currentMode.label }}</span></div>
        <div v-for="group in MODE_GROUPS" :key="group.label" class="ws-mode__group">
          <div class="ws-mode__label">{{ group.label }}</div>
          <button
            v-for="key in group.keys" :key="key" type="button"
            class="ws-mode__option" :class="{ 'ws-mode__option--on': mode === key }"
            role="option" :aria-selected="mode === key"
            :title="`${getMode(key).note}`" @click="pickMode(key)"
          >
            <span class="ws-mode__row">
              <span class="ws-mode__name">{{ getMode(key).label }}</span>
              <span class="ws-mode__tag" :data-state="getMode(key).readiness">{{ getMode(key).readinessLabel }}</span>
            </span>
            <span class="ws-mode__meta">{{ getMode(key).host }} · {{ getMode(key).auth }}</span>
          </button>
        </div>
        <p class="ws-mode__note">切换仅改变界面模式声明，不发起任何请求或付费任务。API 两格的数据层由旧插件 0.6.2 实现并已跑通，R1 面板尚未接线。</p>
      </div>
    </header>

    <div v-if="degraded" class="ws-drawer__alert" style="width: var(--ws-shell-w); max-width: 100%; margin: 0; padding: 6px 10px; border-radius: 0">
      宿主没有响应（8 秒内未完成握手）。先重载本页；仍失败请到「属性」页查看诊断。
      <button type="button" class="ws-btn ws-btn--ghost" style="width: auto; padding: 0 10px; margin-left: 8px" @click="emit('reload')">重载面板</button>
    </div>

    <!-- 四区主体：顶栏 / 图标栏 / 任务面板 / 资产库窄侧栏（无 3D 视口） -->
    <main class="ws-body">
      <rail-nav :active="activeKey" @select="selectRail" />
      <task-panel
        :active-key="activeKey" :ready="ready" :auth-ready="authReady"
        @region="emit('region', $event)" @need-login="emit('need-login')"
      />

      <div class="ws-scrim" :class="{ 'ws-scrim--open': rightOpen }" @click="setDeskOpen(false)" />
      <right-panel
        :tab="rightTab" :open="rightOpen" :ready="ready" :auth-ready="authReady"
        :caps="caps" :live-region="liveRegion" :ping-ms="pingMs" :events="events"
        :last-error="lastError" :loading="loading" :mode="mode"
        @update:tab="rightTab = $event" @update:open="setDeskOpen($event)"
        @region="emit('region', $event)" @need-login="emit('need-login')"
        @ping="emit('ping')" @refresh="emit('refresh')"
      />

      <dcc-drawer v-if="drawerOpen" :bridge-status="bridgeStatus" @close="drawerOpen = false" />

      <!-- 登录门：无中央视口后覆盖整个主体，登录后放行 -->
      <div v-if="ready && !authReady" class="ws-gate" style="position: absolute; inset: 0; background: rgba(0,0,0,.78); z-index: 70">
        <login-gate @ready="onLoggedIn" />
      </div>
    </main>

    <!-- 官网右下角首次访问欢迎卡 -->
    <div v-if="showOnboard" class="ws-onboard">
      <button type="button" class="ws-onboard__close" @click="closeOnboard">✕</button>
      <div class="ws-onboard__title">让3D创作更简单</div>
      <div class="ws-onboard__list">
        <div v-for="item in ONBOARD_ITEMS" :key="item.label" class="ws-onboard__item">
          <i class="i" :class="`i--${item.icon}`" /><span>{{ item.label }}</span>
        </div>
      </div>
      <button type="button" class="ws-btn" @click="closeOnboard">开始创作</button>
    </div>
  </div>
</template>
