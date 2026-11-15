<script setup lang="ts">
/**
 * 中央 3D 视口的「填满式画布」。
 * 官网在空场景时视口确实是空的；R1 按 2026-11-15 的口径要求黑色区域不留白，
 * 于是用官网自己的视觉语言（网格 / HUD / 胶囊 / 卡片）把整块视口铺满：
 *   顶部状态条 → 中部预览舞台（吃掉全部剩余高度） → 功能域快捷坞 → 底部工具条。
 * 这里不渲染 Three.js 模型（Max 场景由宿主接管），也不发任何 action；
 * 快捷坞复用 StudioShell 已有的 selectRail，属于真实交互。
 */
import { computed } from 'vue'
import { PANEL_MAP, RAIL_GROUPS, VIEWER_TOOLS } from './catalog'

const props = defineProps<{
  activeKey: string
  ready: boolean
  authReady: boolean
  version: string
  pingMs: number | null
  hint: string
}>()
const emit = defineEmits<{ (e: 'select', key: string): void }>()

const stage = computed(() => {
  if (props.activeKey === 'model') {
    return {
      title: '生成模型',
      icon: 'generate',
      state: '已接线 · 可生成',
      desc: '文字 / 图片 → 高精度 3D 模型，生成结果自动进入右侧资产面板',
      chips: ['高精度模型 · 50 积分', '智能网格 P2.0 · 100 积分', 'AI 模型 H3.1', '导出 → 3ds Max'],
    }
  }
  const spec = PANEL_MAP[props.activeKey]
  if (!spec) {
    return { title: '工作台', icon: 'cube', state: 'UI 复刻', desc: '在左侧图标栏选择一个功能域', chips: ['6 个功能域', '10 个叶子面板'] }
  }
  const chips: string[] = []
  for (const c of spec.controls) {
    if ('label' in c && c.label) chips.push(c.label)
    else if (c.kind === 'upload') chips.push(c.title)
    else if (c.kind === 'notice') chips.push(c.text)
    else if (c.kind === 'resolution') chips.push(c.options.join(' / '))
    else if (c.kind === 'examples') chips.push(c.items[0]?.label ?? '')
    else if (c.kind === 'library') chips.push(c.cards[0] ?? '')
    if (chips.length >= 4) break
  }
  const shown = chips.filter(Boolean).slice(0, 4)
  if (spec.credits) shown.push(`${spec.credits} 积分`)
  if (shown.length < 3) shown.push('官网控件 1:1 复刻')
  const firstText = spec.controls.find((c) => c.kind === 'text')
  const desc = firstText && firstText.kind === 'text'
    ? firstText.text
    : `${spec.title}：官网控件 1:1 复刻，当前未接入云端任务`
  return { title: spec.title, icon: spec.icon, state: 'UI 复刻 · 未接线', desc, chips: shown.slice(0, 5) }
})

const statusText = computed(() =>
  props.ready ? (props.authReady ? '● 已连接 Studio' : '○ 未登录') : '○ 等待握手',
)
</script>

<template>
  <div class="ws-stage">
    <div class="ws-stage__grid" aria-hidden="true" />

    <div class="ws-stage__top">
      <div class="ws-stage__viewlabel"><i class="i i--cube" />3D 视口 · 空白场景</div>
      <div class="ws-viewer__banner"><span class="ws-badge">New</span> 免费试用 · 每月免费积分</div>
      <div class="ws-stage__status">
        <span :class="{ 'ws-status--ok': ready && authReady }">{{ statusText }}</span>
        <span class="ws-stage__sep">/</span>
        <span>{{ version }}</span>
        <span v-if="pingMs !== null" class="ws-stage__sep">· {{ pingMs }} ms</span>
      </div>
    </div>

    <div class="ws-stage__canvas">
      <div class="ws-stage__axis ws-stage__axis--tl">PERSPECTIVE · 透视视图</div>
      <div class="ws-stage__axis ws-stage__axis--tr">GRID 1m · 单位 m</div>
      <div class="ws-stage__axis ws-stage__axis--bl">X+ / Y+ / Z+ · 世界坐标</div>
      <div class="ws-stage__axis ws-stage__axis--br">MAX SCENE · 宿主接管</div>
      <div class="ws-stage__cross" aria-hidden="true" />
      <div class="ws-stage__frame" aria-hidden="true" />

      <div class="ws-stage__center">
        <div class="ws-stage__glyph"><i class="i" :class="`i--${stage.icon}`" /></div>
        <h2 class="ws-stage__title">{{ stage.title }}</h2>
        <p class="ws-stage__desc">{{ stage.desc }}</p>
        <div class="ws-stage__chips">
          <span v-for="chip in stage.chips" :key="chip" class="ws-chip">{{ chip }}</span>
        </div>
        <div class="ws-stage__state" :class="{ 'ws-stage__state--on': activeKey === 'model' }">
          <i class="i i--cube" />{{ stage.state }}
        </div>
      </div>

      <div v-if="hint" class="ws-stage__notice">{{ hint }}</div>
    </div>

    <div class="ws-stage__dock" aria-label="功能域快捷入口">
      <button
        v-for="group in RAIL_GROUPS" :key="group.key" type="button"
        class="ws-stage__tile" :class="{ 'ws-stage__tile--on': activeKey === group.key }"
        :title="`切换到 ${group.label}`" @click="emit('select', group.key)"
      >
        <i class="i" :class="`i--${group.icon}`" />
        <span class="ws-stage__tile-label">{{ group.label }}</span>
        <span class="ws-stage__tile-state">{{ group.wired ? '已接线' : 'UI 复刻' }}</span>
      </button>
    </div>

    <div class="ws-stage__foot">
      <span class="ws-stage__hint">左：功能域　·　中：3D 视口（Max 场景由宿主接管）　·　右：资产 / 属性 / 历史</span>
      <div class="ws-viewer__tools">
        <i v-for="tool in VIEWER_TOOLS" :key="tool" class="i" :class="`i--${tool}`" />
      </div>
    </div>
  </div>
</template>
