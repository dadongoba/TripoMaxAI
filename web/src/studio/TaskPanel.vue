<script setup lang="ts">
import { computed } from 'vue'
import Generate from '../Generate.vue'
import GenericPanel from './GenericPanel.vue'
import { PANEL_MAP } from './catalog'
import { useMessage } from 'naive-ui'

const props = defineProps<{ activeKey: string; ready: boolean; authReady: boolean }>()
const emit = defineEmits<{
  (e: 'region', value: string): void
  (e: 'need-login'): void
}>()

const message = useMessage()
const spec = computed(() => PANEL_MAP[props.activeKey])
const title = computed(() => (props.activeKey === 'model' ? '生成模型' : spec.value?.title ?? '工作台'))
const icon = computed(() => (props.activeKey === 'model' ? 'generate' : spec.value?.icon ?? 'cube'))

function unwired(label: string) {
  message.info(`${label}：R1 当前仅接入文生模型与资产导出，未产生云端任务`, { duration: 3500 })
}
</script>

<template>
  <section class="ws-task" aria-label="单任务面板">
    <header class="ws-task__head">
      <i class="i" :class="`i--${icon}`" />
      <h2 class="ws-task__title">{{ title }}</h2>
      <span v-if="activeKey === 'smart-uv'" class="ws-badge">New</span>
      <span class="ws-task__badge">{{ activeKey === 'model' ? '已接线' : 'UI 复刻' }}</span>
    </header>

    <div class="ws-task__notice"><i class="i i--assets" />结果进资产库 · 3D 预览请用 3ds Max 视口</div>

    <div class="ws-task__scroll">
      <p v-if="!ready" class="ws-note">等待宿主握手…</p>
      <p v-else-if="!authReady" class="ws-note">请先登录 Studio 会话，再使用工作台功能。</p>
      <generate v-else-if="activeKey === 'model'" @region="emit('region', $event)" @need-login="emit('need-login')" />
      <generic-panel v-else-if="spec" :spec="spec" @unwired="unwired" />
      <p v-else class="ws-note">未找到该功能面板。</p>

      <div v-if="activeKey !== 'model'" class="ws-task__fill" aria-label="流程示意">
        <div class="ws-task__flow">
          <div class="ws-task__flow-step"><i class="i i--add-image" /><span>输入素材</span></div>
          <span class="ws-task__flow-arrow">›</span>
          <div class="ws-task__flow-step"><i class="i" :class="`i--${icon}`" /><span>{{ title }}</span></div>
          <span class="ws-task__flow-arrow">›</span>
          <div class="ws-task__flow-step"><i class="i i--assets" /><span>资产库</span></div>
          <span class="ws-task__flow-arrow">›</span>
          <div class="ws-task__flow-step"><i class="i i--switch" /><span>3ds Max</span></div>
        </div>
        <p class="ws-task__fill-note">
          生成结果统一进入资产库 · 3D 预览请用 3ds Max 视口<br />该面板不会产生云端任务，也不消耗积分
        </p>
      </div>
    </div>
  </section>
</template>
