<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NButton, NEmpty, NSpin, NTag } from 'naive-ui'
import { invoke } from './host/bridge'

interface AssetFlags {
  rigged?: boolean | null
  segmented?: boolean | null
  textured?: boolean | null
  smartMesh?: boolean | null
}

interface AssetItem {
  projectId: string
  shortId: string
  name: string
  isOwner?: boolean | null
  status: string
  type: string
  rigType: string
  flags: AssetFlags
}

interface AssetPage {
  items: AssetItem[]
  offset: number
  size: number
  total: number | null
  hasMore: boolean | null
  readOnly: boolean
  region?: string
}

// 宿主实际使用的区域（按 CDP 上打开的页面判定）回给父组件，避免界面显示配置值。
const emit = defineEmits<{ (e: 'region', value: string): void }>()

const PAGE_SIZE = 12
const FILTERS = [
  { label: '全部', value: 'all' },
  { label: '已绑骨', value: 'rigged' },
  { label: '已贴图', value: 'textured' },
  { label: '智能网格', value: 'smart_mesh' },
] as const

const items = ref<AssetItem[]>([])
const offset = ref(0)
const total = ref<number | null>(null)
const hasMore = ref<boolean | null>(null)
const assetType = ref<string>('all')
const loading = ref(false)
const loadedOnce = ref(false)
const error = ref<{ code: string; message: string; retryable: boolean } | null>(null)

const rangeLabel = computed(() => {
  if (!items.value.length) return ''
  const start = offset.value + 1
  const end = offset.value + items.value.length
  return total.value === null ? `${start}–${end}` : `${start}–${end} / ${total.value}`
})

const canPrev = computed(() => offset.value > 0 && !loading.value)
const canNext = computed(() => {
  if (loading.value) return false
  if (hasMore.value !== null) return hasMore.value
  return items.value.length === PAGE_SIZE
})

function explain(code: string): string {
  if (code === 'E_NOT_LOGGED_IN') return '没有可用的 Studio 会话：请先去「Studio 模式」登录，再回来刷新。'
  if (code === 'E_STUDIO_UNAVAILABLE') return 'Studio 数据层不可用：先在 Studio 模式打开官网工作页，再重试。'
  if (code === 'E_TIMEOUT') return 'Studio 响应超时：稍后重试，或检查浏览器是否卡住。'
  return ''
}

async function load(next = offset.value) {
  loading.value = true
  error.value = null
  try {
    const page = await invoke<AssetPage>('assets.list', {
      offset: next,
      size: PAGE_SIZE,
      assetType: assetType.value,
      assetFilter: 'mine',
    })
    items.value = page.items
    offset.value = page.offset
    total.value = page.total
    hasMore.value = page.hasMore
    if (page.region) emit('region', page.region)
  } catch (err) {
    const e = err as { code?: string; message?: string; retryable?: boolean }
    error.value = {
      code: e?.code ?? 'E_INTERNAL',
      message: e?.message ?? String(err),
      retryable: Boolean(e?.retryable),
    }
    items.value = []
  } finally {
    loading.value = false
    loadedOnce.value = true
  }
}

function changeFilter(value: string) {
  assetType.value = value
  void load(0)
}

onMounted(() => {
  void load(0)
})

defineExpose({ reload: () => load(offset.value) })
</script>

<template>
  <section class="assets">
    <div class="assets__bar">
      <div class="assets__filters">
        <button
          v-for="f in FILTERS"
          :key="f.value"
          class="chip"
          :class="{ 'chip--on': assetType === f.value }"
          type="button"
          @click="changeFilter(f.value)"
        >
          {{ f.label }}
        </button>
      </div>
      <n-button size="tiny" quaternary :loading="loading" @click="load(offset)">刷新</n-button>
    </div>

    <div v-if="loading && !items.length" class="assets__state">
      <n-spin size="small" />
      <span class="assets__muted">读取 Studio 资产…</span>
    </div>

    <div v-else-if="error" class="assets__error">
      <p class="assets__err-title">{{ error.code }}</p>
      <!-- 具体原因优先：宿主把真实失败原因放在 message 里（例如缺 websocket-client、
           找不到工作页），通用建议只作补充，不能把它盖掉。 -->
      <p class="assets__err-msg">{{ error.message }}</p>
      <p v-if="explain(error.code)" class="assets__err-hint">{{ explain(error.code) }}</p>
      <n-button v-if="error.retryable || error.code === 'E_NOT_LOGGED_IN'" size="tiny" @click="load(offset)">
        重试
      </n-button>
    </div>

    <div v-else-if="loadedOnce && !items.length" class="assets__state assets__state--empty">
      <n-empty description="这个筛选下没有资产" size="small" />
    </div>

    <ul v-else class="assets__list">
      <li v-for="item in items" :key="item.projectId" class="asset">
        <div class="asset__head">
          <span class="asset__name" :title="item.name">{{ item.name }}</span>
          <span class="asset__id">{{ item.shortId }}</span>
        </div>
        <div class="asset__tags">
          <n-tag v-if="item.flags?.rigged" size="tiny" :bordered="false" type="success">已绑骨</n-tag>
          <n-tag v-if="item.flags?.textured" size="tiny" :bordered="false" type="info">已贴图</n-tag>
          <n-tag v-if="item.flags?.smartMesh" size="tiny" :bordered="false">智能网格</n-tag>
          <n-tag v-if="item.flags?.segmented" size="tiny" :bordered="false" type="warning">已分段</n-tag>
          <n-tag v-if="item.rigType" size="tiny" :bordered="false" type="warning">{{ item.rigType }}</n-tag>
        </div>
      </li>
    </ul>

    <div v-if="items.length" class="assets__foot">
      <span class="assets__range">{{ rangeLabel }}</span>
      <div class="assets__pager">
        <n-button size="tiny" :disabled="!canPrev" @click="load(Math.max(0, offset - PAGE_SIZE))">
          上一页
        </n-button>
        <n-button size="tiny" :disabled="!canNext" @click="load(offset + PAGE_SIZE)">
          下一页
        </n-button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.assets {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.assets__bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.assets__filters {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.chip {
  border: 1px solid #e5e8ee;
  background: #fff;
  color: #4b5563;
  border-radius: 11px;
  padding: 2px 9px;
  font-size: 12px;
  line-height: 18px;
  cursor: pointer;
}

.chip--on {
  border-color: #2f6feb;
  color: #2f6feb;
  background: #eef3fe;
}

.assets__state {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px 0;
}

.assets__state--empty {
  justify-content: center;
}

.assets__muted {
  color: #9aa1ab;
  font-size: 12px;
}

.assets__error {
  border: 1px solid #f5c2c0;
  background: #fff5f4;
  border-radius: 6px;
  padding: 8px 10px;
}

.assets__err-title {
  margin: 0 0 2px;
  font-size: 12px;
  font-weight: 500;
  color: #c0392b;
}

.assets__err-msg {
  margin: 0 0 6px;
  font-size: 12px;
  color: #7a3a33;
  line-height: 1.6;
  word-break: break-word;
}

.assets__err-hint {
  margin: 0 0 8px;
  font-size: 11px;
  color: #9a8b88;
  line-height: 1.5;
}

.assets__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.asset {
  border: 1px solid #e8ebf0;
  background: #fff;
  border-radius: 6px;
  padding: 7px 9px;
}

.asset__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.asset__name {
  font-size: 13px;
  color: #1f2329;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.asset__id {
  flex: none;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11px;
  color: #9aa1ab;
}

.asset__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}

.assets__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.assets__range {
  font-size: 11px;
  color: #9aa1ab;
  font-variant-numeric: tabular-nums;
}

.assets__pager {
  display: flex;
  gap: 6px;
}
</style>
