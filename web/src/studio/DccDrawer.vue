<script setup lang="ts">
import { DCC_LIST } from './catalog'

defineProps<{ bridgeStatus?: string }>()
const emit = defineEmits<{ (e: 'close'): void }>()
</script>

<template>
  <aside class="ws-drawer" aria-label="发送至 3D 软件">
    <div class="ws-drawer__head">
      <h3 class="ws-drawer__title">发送至 3D 软件</h3>
      <button type="button" class="ws-iconbtn" style="width: 24px; height: 24px; border: 0" @click="emit('close')">
        <i class="i i--x" />
      </button>
    </div>
    <div class="ws-drawer__alert">
      <template v-if="bridgeStatus">{{ bridgeStatus }}</template>
      <template v-else>未连接 · 请在 3ds Max 中启动插件内置导入服务（本地端口 60630）</template>
    </div>
    <div class="ws-drawer__list">
      <div v-for="dcc in DCC_LIST" :key="dcc.key" class="ws-dcc" :class="{ 'ws-dcc--active': dcc.key === '3ds_max' }">
        <div class="ws-dcc__glyph">{{ dcc.name.slice(0, 2) }}</div>
        <span class="ws-dcc__name">{{ dcc.name }}</span>
        <span class="ws-dcc__ver">{{ dcc.version }}</span>
        <span v-if="dcc.key === '3ds_max'" class="ws-dcc__tag">当前插件</span>
      </div>
      <p class="ws-note">
        官网该抽屉每项带开关 + 安装按钮；R1 只展示已核实的桥接矩阵（端口 / 格式 / preset / 贴图打包），
        不复制官网的安装与开关动作。
      </p>
    </div>
  </aside>
</template>
