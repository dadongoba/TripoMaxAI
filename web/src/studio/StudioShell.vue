<script setup lang="ts">
import { computed, ref } from 'vue'
import LoginGate from '../LoginGate.vue'
import RailNav from './RailNav.vue'
import TaskPanel from './TaskPanel.vue'
import RightPanel from './RightPanel.vue'
import type { Capabilities, RightTab } from './types'
import DccDrawer from './DccDrawer.vue'
import { ONBOARD_ITEMS, TOP_NAV, VIEWER_TOOLS } from './catalog'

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
}>()
const emit = defineEmits<{
  (e: 'logged-in', region: string): void
  (e: 'region', value: string): void
  (e: 'need-login'): void
  (e: 'ping'): void
  (e: 'refresh'): void
  (e: 'reload'): void
}>()

const activeKey = ref('model')
const rightTab = ref<RightTab>('assets')
const rightOpen = ref(false)
const drawerOpen = ref(false)
const showOnboard = ref(localStorage.getItem('tripo.ws.onboard.v1') !== 'done')
const viewerHint = ref('准备好创造新的 3D 模型了吗？')

const bridgeStatus = computed(() =>
  props.ready ? '已连接 · 插件内置导入服务 60630' : '未连接 · 等待宿主握手',
)

function closeOnboard() {
  showOnboard.value = false
  localStorage.setItem('tripo.ws.onboard.v1', 'done')
}

function onNav(label: string) {
  if (label === '资产') {
    rightTab.value = 'assets'
    rightOpen.value = true
    viewerHint.value = '我的资产：在右侧资产面板查看、导出并导入 3ds Max'
  } else if (label === '活动') {
    viewerHint.value = '活动页不在 R1 插件复刻范围内，请在官网查看'
  } else {
    viewerHint.value = '准备好创造新的 3D 模型了吗？'
  }
}

function onLoggedIn(region: string) {
  emit('logged-in', region)
}

function selectRail(key: string) {
  activeKey.value = key
}
</script>

<template>
  <div class="ws-root">
    <!-- 顶栏 60px / inner 48px 胶囊 -->
    <header class="ws-topbar">
      <div class="ws-topbar__inner">
        <div class="ws-topbar__left">
          <div class="ws-logo"><i class="i i--generate" /><span class="ws-logo__word">Tripo</span></div>
          <div class="ws-sep" />
          <button type="button" class="ws-navbtn ws-navbtn--active">3D 工作台 <i class="i i--caret" /></button>
          <div class="ws-sep ws-topbar__nav" />
          <div class="ws-topbar__nav" style="display: flex; gap: 8px">
            <button v-for="label in TOP_NAV" :key="label" type="button" class="ws-navbtn" @click="onNav(label)">{{ label }}</button>
          </div>
        </div>
        <div class="ws-topbar__right">
          <button type="button" class="ws-iconbtn ws-topbar__toggle" title="资产 / 属性 / 历史记录" @click="rightOpen = !rightOpen"><i class="i i--assets" /></button>
          <button type="button" class="ws-iconbtn" title="帮助" @click="rightTab = 'properties'; rightOpen = true"><i class="i i--chat-question-b" /></button>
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
    </header>

    <div v-if="degraded" class="ws-drawer__alert" style="margin: 4px 12px 0">
      宿主没有响应（8 秒内未完成握手）。先重载本页；仍失败请到「属性」页查看诊断。
      <button type="button" class="ws-btn ws-btn--ghost" style="width: auto; padding: 0 10px; margin-left: 8px" @click="emit('reload')">重载面板</button>
    </div>

    <!-- 五区主体 -->
    <main class="ws-body">
      <rail-nav :active="activeKey" @select="selectRail" />
      <task-panel
        :active-key="activeKey" :ready="ready" :auth-ready="authReady"
        @region="emit('region', $event)" @need-login="emit('need-login')"
      />

      <div class="ws-viewer">
        <div class="ws-viewer__banner"><span class="ws-badge">New</span> 免费试用 · 每月免费积分</div>
        <div class="ws-viewer__empty">
          <h2>{{ viewerHint }}</h2>
          <p>在左侧选择功能域并填写参数，生成结果会进入右侧资产面板。<br />导出后可直接导入当前 3ds Max 场景。</p>
        </div>
        <div class="ws-viewer__hint"><span>左：功能域</span><span>中：3D 视口（Max 场景由宿主接管）</span><span>右：资产 / 属性 / 历史</span></div>
        <div class="ws-viewer__tools">
          <i v-for="tool in VIEWER_TOOLS" :key="tool" class="i" :class="`i--${tool}`" />
        </div>

        <!-- 插件特有的登录门：官网工作台没有，但 R1 需要会话才能取数 -->
        <div v-if="ready && !authReady" class="ws-gate" style="position: absolute; inset: 0; background: rgba(0,0,0,.72); z-index: 20">
          <login-gate @ready="onLoggedIn" />
        </div>
      </div>

      <div class="ws-scrim" :class="{ 'ws-scrim--open': rightOpen }" @click="rightOpen = false" />
      <right-panel
        :tab="rightTab" :open="rightOpen" :ready="ready" :auth-ready="authReady"
        :caps="caps" :live-region="liveRegion" :ping-ms="pingMs" :events="events"
        :last-error="lastError" :loading="loading"
        @update:tab="rightTab = $event" @update:open="rightOpen = $event"
        @region="emit('region', $event)" @need-login="emit('need-login')"
        @ping="emit('ping')" @refresh="emit('refresh')"
      />

      <dcc-drawer v-if="drawerOpen" :bridge-status="bridgeStatus" @close="drawerOpen = false" />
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
