<script setup lang="ts">
import { ref } from 'vue'
import { RAIL_GROUPS } from './catalog'

const props = defineProps<{ active: string }>()
const emit = defineEmits<{ (e: 'select', key: string): void }>()

const expanded = ref<Record<string, boolean>>({})

function pick(key: string, group: (typeof RAIL_GROUPS)[number]) {
  if (group.caret) expanded.value[group.key] = !expanded.value[group.key]
  emit('select', group.children?.length && expanded.value[group.key] ? group.children[0].key : key)
}

function isActive(key: string, group: (typeof RAIL_GROUPS)[number]): boolean {
  if (props.active === key) return true
  return Boolean(group.children?.some((child) => child.key === props.active))
}
</script>

<template>
  <nav class="ws-rail" aria-label="工作台功能域">
    <template v-for="group in RAIL_GROUPS" :key="group.key">
      <div v-if="!group.children" class="ws-rail__group">
        <button
          type="button"
          class="ws-rail__item"
          :class="{ 'ws-rail__item--active': isActive(group.key, group) }"
          :title="group.label"
          @click="emit('select', group.key)"
        >
          <i class="i" :class="`i--${group.icon}`" />
          <span class="ws-rail__label">{{ group.label }}</span>
        </button>
      </div>
      <div v-else class="ws-rail__group" :class="{ 'ws-rail__group--open': expanded[group.key] }">
        <button
          type="button"
          class="ws-rail__item"
          :class="{ 'ws-rail__item--active': isActive(group.key, group) }"
          :title="group.label"
          @click="pick(group.key, group)"
        >
          <i class="i" :class="`i--${group.icon}`" />
          <span class="ws-rail__label">{{ group.label }}</span>
          <i class="i i--caret ws-rail__caret" :style="{ transform: expanded[group.key] ? 'rotate(0deg)' : 'rotate(180deg)' }" />
        </button>
        <template v-if="expanded[group.key]">
          <button
            v-for="child in group.children"
            :key="child.key"
            type="button"
            class="ws-rail__item"
            :class="{ 'ws-rail__item--active': active === child.key }"
            :title="child.label"
            @click="emit('select', child.key)"
          >
            <i class="i" :class="`i--${child.icon}`" />
            <span class="ws-rail__label">{{ child.label }}</span>
          </button>
        </template>
      </div>
    </template>
  </nav>
</template>
