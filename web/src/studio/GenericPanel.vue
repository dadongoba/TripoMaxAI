<script setup lang="ts">
import { reactive } from 'vue'
import type { Control, PanelSpec } from './catalog'

const props = defineProps<{ spec: PanelSpec }>()
const emit = defineEmits<{ (e: 'unwired', label: string): void }>()

/** 控件状态纯本地：这些面板不产生任何 action，只复刻官网的 UI 与交互状态。 */
const state = reactive<Record<number, { value: string | number | boolean; text: string }>>({})
props.spec.controls.forEach((c: Control, i: number) => {
  let value: string | number | boolean = ''
  if (c.kind === 'segmented') value = c.initial ?? 0
  else if (c.kind === 'switch') value = c.initial ?? false
  else if (c.kind === 'slider') value = c.initial
  else if (c.kind === 'resolution') value = c.options[0]
  else if (c.kind === 'chips') value = c.options[0]
  else if (c.kind === 'select') value = c.options[0].value
  else if (c.kind === 'library') value = c.chips[0]
  state[i] = { value, text: '' }
})

/** 模板里按索引取控件；Vue 模板对联合类型的窄化不稳，这里显式放宽。 */
const c = (i: number): any => props.spec.controls[i]

function toggleSwitch(i: number) {
  state[i].value = !state[i].value
}
</script>

<template>
  <div class="ws-generic">
    <template v-for="(control, i) in spec.controls" :key="i">
      <!-- 说明语 -->
      <p v-if="c(i).kind === 'text'" class="ws-note" style="font-size: 12px; color: var(--ws-text-2)">
        {{ c(i).text }}
      </p>

      <!-- 约束 / 提示 -->
      <p v-else-if="c(i).kind === 'notice'" class="ws-note" :class="c(i).tone === 'warn' ? 'ws-warn' : ''">
        {{ c(i).text }}
      </p>

      <!-- 示例图占位（官网是图片，这里保留 1:1 的卡片网格与「不适用」红叉语义） -->
      <div v-else-if="c(i).kind === 'examples'" class="ws-grid" style="margin-top: 8px">
        <div v-for="(ex, j) in c(i).items" :key="j" class="ws-tile" :style="{ width: '106px', height: '88px' }">
          <div style="flex: 1; display: flex; align-items: center; justify-content: center">
            <i class="i" :class="`i--${ex.icon || 'cube'}`" :style="{ fontSize: '24px', color: ex.bad ? 'var(--ws-red)' : 'var(--ws-text-3)' }" />
          </div>
          <div class="ws-tile__label">{{ ex.bad ? '✕ ' : '' }}{{ ex.label }}</div>
        </div>
      </div>

      <!-- 分段选择 -->
      <div v-else-if="c(i).kind === 'segmented'" class="ws-section">
        <p class="ws-section__title">{{ c(i).label }}</p>
        <div class="ws-tabs" style="margin-bottom: 0; position: relative">
          <div class="ws-tabs__thumb" :style="{ width: `${100 / c(i).options.length}%`, transform: `translateX(${Number(state[i].value) * 100}%)` }" />
          <button
            v-for="(opt, j) in c(i).options" :key="opt" type="button"
            class="ws-tabs__btn" :class="{ 'ws-tabs__btn--on': state[i].value === j }"
            @click="state[i].value = j"
          >{{ opt }}</button>
        </div>
      </div>

      <!-- 开关 -->
      <div v-else-if="c(i).kind === 'switch'" class="ws-section">
        <div class="ws-row">
          <span class="ws-row__label">{{ c(i).label }} <span v-if="c(i).badge" class="ws-badge">{{ c(i).badge }}</span></span>
          <button type="button" class="ws-switch" :class="{ 'ws-switch--on': state[i].value }" :aria-pressed="Boolean(state[i].value)" @click="toggleSwitch(i)">
            <span class="ws-switch__dot" />
          </button>
        </div>
      </div>

      <!-- 滑条 -->
      <div v-else-if="c(i).kind === 'slider'" class="ws-section">
        <div class="ws-row">
          <span class="ws-row__label">{{ c(i).label }}</span>
          <span class="ws-row__value">{{ Number(state[i].value).toLocaleString() }} {{ c(i).unit || '' }}</span>
        </div>
        <input class="ws-range" type="range" :min="c(i).min" :max="c(i).max" :step="c(i).step" v-model.number="state[i].value" />
      </div>

      <!-- 分辨率（8K 锁定） -->
      <div v-else-if="c(i).kind === 'resolution'" class="ws-section">
        <p class="ws-section__title">{{ c(i).label }}</p>
        <div class="ws-chips">
          <button v-for="opt in c(i).options" :key="opt" type="button" class="ws-chip" :class="{ 'ws-chip--on': state[i].value === opt }"
            :disabled="(c(i).locked || []).includes(opt)" @click="state[i].value = opt">
            {{ opt }}<span v-if="(c(i).locked || []).includes(opt)"> 🔒</span>
          </button>
        </div>
      </div>

      <!-- 上传区 -->
      <div v-else-if="c(i).kind === 'upload'" class="ws-section">
        <button type="button" class="ws-upload" @click="emit('unwired', c(i).title)">
          <i class="i i--images" />
          <span class="ws-upload__title">{{ c(i).title }}</span>
          <span class="ws-upload__hint">{{ c(i).hint }}</span>
        </button>
      </div>

      <!-- 下拉 -->
      <div v-else-if="c(i).kind === 'select'" class="ws-section">
        <p class="ws-section__title">{{ c(i).label }}</p>
        <select class="ws-select" style="width: 100%" v-model="state[i].value">
          <option v-for="opt in c(i).options" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
        </select>
      </div>

      <!-- 筛选 chips -->
      <div v-else-if="c(i).kind === 'chips'" class="ws-section">
        <p class="ws-section__title">{{ c(i).label }}</p>
        <div class="ws-chips">
          <button v-for="opt in c(i).options" :key="opt" type="button" class="ws-chip" :class="{ 'ws-chip--on': state[i].value === opt }" @click="state[i].value = opt">{{ opt }}</button>
        </div>
      </div>

      <!-- 提示词 -->
      <div v-else-if="c(i).kind === 'prompt'" class="ws-section">
        <div class="ws-row"><span class="ws-row__label">{{ c(i).label }}</span><span class="ws-row__value">{{ state[i].text.length }} / {{ c(i).max }}</span></div>
        <textarea class="ws-textarea" rows="3" :maxlength="c(i).max" :placeholder="c(i).placeholder || ''" v-model="state[i].text" />
      </div>

      <!-- 动作库 -->
      <div v-else-if="c(i).kind === 'library'" class="ws-section">
        <input class="ws-input" :placeholder="c(i).searchPlaceholder" v-model="state[i].text" />
        <div class="ws-chips" style="margin: 8px 0">
          <button v-for="chip in c(i).chips" :key="chip" type="button" class="ws-chip" :class="{ 'ws-chip--on': state[i].value === chip }" @click="state[i].value = chip">{{ chip }}</button>
        </div>
        <div class="ws-grid">
          <div v-for="card in c(i).cards" :key="card" class="ws-tile" style="width: 68px; height: 68px">
            <div style="flex: 1; display: flex; align-items: center; justify-content: center"><i class="i i--t-pose" style="font-size: 20px; color: var(--ws-text-3)" /></div>
            <div class="ws-tile__label">{{ card }}</div>
          </div>
        </div>
      </div>
    </template>

    <p v-if="spec.footerNote" class="ws-note">{{ spec.footerNote }}</p>

    <div v-if="spec.actionLabel" style="margin-top: 16px">
      <button type="button" class="ws-btn" disabled :title="'R1 当前未接入该能力'">
        <i class="i i--speed-bolt" />
        {{ spec.actionLabel }} <span v-if="spec.credits">⓿{{ spec.credits }}</span>
      </button>
      <p class="ws-note">该按钮按官网形态 1:1 复刻，但 R1 当前仅接入文生模型与资产导出，点击不会产生云端任务。</p>
    </div>
    <p v-else class="ws-note">R1 当前仅接入文生模型与资产导出；本面板为 1:1 UI 复刻，不产生云端任务。</p>
  </div>
</template>
