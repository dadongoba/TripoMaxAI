<script setup lang="ts">
import { computed, h, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { NButton, NEmpty, NSpin, NTag, useDialog, useMessage } from 'naive-ui'
import { invoke, type JobProgress } from './host/bridge'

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
// need-login：会话过期时把控制权交回登录门，别让用户对着 401 自己猜。
const emit = defineEmits<{ (e: 'region', value: string): void; (e: 'need-login'): void }>()

const PAGE_SIZE = 12
// 顺序与文案对齐官网资产页的筛选 chips（源码里 Tn 枚举：
// all / smart_mesh / textured / untextured / rigged）。
const FILTERS = [
  { label: '全部', value: 'all' },
  { label: '智能网格', value: 'smart_mesh' },
  { label: '存在贴图', value: 'textured' },
  { label: '无贴图', value: 'untextured' },
  { label: '已骨骼绑定', value: 'rigged' },
] as const
// 官网资产页还有「我的资产 / 已收藏」两个归属页签；后端 assetFilter 早就支持，
// 之前前端写死 mine，这次接上线。
const OWNERS = [
  { label: '我的资产', value: 'mine' },
  { label: '已收藏', value: 'collected' },
] as const

const items = ref<AssetItem[]>([])
const offset = ref(0)
const total = ref<number | null>(null)
const hasMore = ref<boolean | null>(null)
const assetType = ref<string>('all')
const assetOwner = ref<string>('mine')
// 纯 UI 状态：7 项筛选收进浮层，不参与任何请求 / 付费链路。
const filterOpen = ref(false)
const activeOwnerLabel = computed(
  () => OWNERS.find((o) => o.value === assetOwner.value)?.label ?? '我的资产',
)
const activeFilterLabel = computed(
  () => FILTERS.find((f) => f.value === assetType.value)?.label ?? '全部',
)
const activeFilterCount = computed(
  () => (assetOwner.value !== 'mine' ? 1 : 0) + (assetType.value !== 'all' ? 1 : 0),
)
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
  if (code === 'E_NOT_LOGGED_IN') return '登录已过期：在面板里重新登录即可，不用切到浏览器。'
  if (code === 'E_STUDIO_UNAVAILABLE') return 'Studio 数据层不可用：先在 Studio 模式打开官网工作页，再重试。'
  if (code === 'E_TIMEOUT') return 'Studio 响应超时：稍后重试，或检查浏览器是否卡住。'
  return ''
}

// ---- M3a：导出 → 下载 → 导入 Max ----------------------------------
//
// 这是全项目第一个会花钱的动作。三条纪律：
// 1. 必须用户点确认才发；确认框里写清「会创建一次真实导出」。
// 2. 失败**不自动重试**——重试等于再提交一次，可能二次计费。
// 3. 超时不算失败：把 studioJobId 留下来，让用户「接回」而不是重新导出。

const dialog = useDialog()
const message = useMessage()

const busyId = ref('')
const phase = ref('')
const percent = ref(0)
const phaseElapsed = ref(0)
let phaseTick: ReturnType<typeof setInterval> | undefined
let phaseStartedAt = 0
const resumable = ref<{ projectId: string; studioJobId: string } | null>(null)

// 导出要提交 + 排队 + 烘焙贴图，后端最长等 240s；前端给 300s 才不会假超时。
// 资产导出 = 提交 + 轮询（最长 240s）+ 下载（子进程窗口 300s），最坏 ≈540s。
const EXPORT_TIMEOUT_MS = 600000

const PHASE_LABEL: Record<string, string> = {
  submitting: '提交导出…',
  submitted: '已受理…',
  exporting: 'Studio 烘焙 FBX…',
  downloading: '下载结果文件…',
  reused: '复用已有导出文件…',
  downloaded: '下载完成',
  importing: '导入 Max…',
}

function startPhaseClock() {
  phaseStartedAt = Date.now()
  phaseElapsed.value = 0
  if (phaseTick) clearInterval(phaseTick)
  phaseTick = setInterval(() => {
    phaseElapsed.value = Math.round((Date.now() - phaseStartedAt) / 1000)
  }, 1000)
}

function stopPhaseClock() {
  if (phaseTick) clearInterval(phaseTick)
  phaseTick = undefined
}

const busyLabel = computed(() => {
  const label = PHASE_LABEL[phase.value] ?? '处理中'
  const progress = phase.value === 'exporting' && percent.value > 0 ? ` ${percent.value}%` : ''
  return `${label}${progress} · ${phaseElapsed.value}s`
})

onUnmounted(stopPhaseClock)

const importing = computed(() => phase.value === 'importing')

function confirmExport(item: AssetItem) {
  if (busyId.value) return
  dialog.warning({
    title: '确认导出到 3ds Max',
    // 用 VNode 而不是字符串：计费提示必须分段显示，用户才会真的读到。
    content: () =>
      h('div', { style: 'line-height:1.75;font-size:13px;color:#3b4252' }, [
        h('p', { style: 'margin:0 0 6px;font-weight:500' }, `${item.name}（${item.shortId}）`),
        h(
          'p',
          { style: 'margin:0 0 6px' },
          '将创建一次真实的 Studio FBX 导出（FBX / 3dsmax 预设 / 2K 贴图），可能消耗导出额度或计费。',
        ),
        h(
          'p',
          { style: 'margin:0;color:#8b8178;font-size:12px' },
          '浏览和翻页不产生任何费用。导出失败不会自动重试，避免重复扣费。',
        ),
      ]),
    positiveText: '确认导出',
    negativeText: '取消',
    onPositiveClick: () => {
      void runExport(item.projectId)
    },
  })
}

async function runExport(projectId: string, resumeJobId?: string) {
  if (busyId.value) return
  busyId.value = projectId
  phase.value = resumeJobId ? 'exporting' : 'submitting'
  percent.value = 0
  startPhaseClock()
  try {
    const download = await invoke<{
      localFile: string
      bytes: number
      studioJobId: string
      reused?: boolean
    }>(
      resumeJobId ? 'asset.resume' : 'asset.export',
      resumeJobId ? { studioJobId: resumeJobId } : { projectId },
      {
        jobTimeoutMs: EXPORT_TIMEOUT_MS,
        onProgress: (p: JobProgress) => {
          if (p.phase) phase.value = p.phase
          if (typeof p.percent === 'number') percent.value = p.percent
        },
      },
    )
    resumable.value = null
    if (download.reused) message.success('复用已有导出文件，未重新烘焙或下载', { duration: 5000 })

    phase.value = 'importing'
    // asset.import 是同步动作（pymxs 只能主线程），会让界面短暂无响应。
    // 先让「导入 Max…」渲染出来，否则用户以为卡死了。
    await nextTick()
    const imported = await invoke<{ objectCount: number; names: string[] }>('asset.import', {
      path: download.localFile,
    })
    message.success(`已导入 ${imported.objectCount} 个对象：${imported.names.slice(0, 3).join('、') || '—'}`)
    phase.value = ''
    percent.value = 0
  } catch (err) {
    const e = err as {
      code?: string
      message?: string
      detail?: { studioJobId?: string }
    }
    phase.value = ''
    percent.value = 0
    // 超时或下载失败的任务都已在 Studio 创建，重新导出就是第二条付费任务；
    // 接回（asset.resume）只做查询/下载，零费用。E_EXPORT_UNKNOWN 不在此列：
    // 提交结果未知时必须先到 Studio 核对。
    const jobId = e?.detail?.studioJobId ?? ''
    if (jobId && (e?.code === 'E_TIMEOUT' || e?.code === 'E_EXPORT_FAILED')) {
      resumable.value = { projectId, studioJobId: jobId }
    }
    message.error(e?.message ?? String(err), { duration: 8000 })
  } finally {
    stopPhaseClock()
    busyId.value = ''
  }
}

async function load(next = offset.value) {
  loading.value = true
  error.value = null
  try {
    const page = await invoke<AssetPage>('assets.list', {
      offset: next,
      size: PAGE_SIZE,
      assetType: assetType.value,
      assetFilter: assetOwner.value,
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
    if (error.value.code === 'E_NOT_LOGGED_IN') {
      // 直接退回登录门：停留在这个错误页只会让人以为插件坏了。
      emit('need-login')
    }
  } finally {
    loading.value = false
    loadedOnce.value = true
  }
}

function changeFilter(value: string) {
  assetType.value = value
  void load(0)
}

function changeOwner(value: string) {
  if (value === assetOwner.value || loading.value) return
  assetOwner.value = value
  void load(0)
}

// 重置两组筛选只发一次 assets.list，避免连续两次请求。
function resetFilters() {
  filterOpen.value = false
  if (assetOwner.value === 'mine' && assetType.value === 'all') return
  assetOwner.value = 'mine'
  assetType.value = 'all'
  void load(0)
}

onMounted(() => {
  void load(0)
})

defineExpose({ reload: () => load(offset.value) })
</script>

<template>
  <section class="assets">
    <!-- 7 项筛选收进一个下拉：124px 窄栏只占一行，选项浮层按需展开。
         归属 / 类型仍走原有 changeOwner / changeFilter，业务链路不变。 -->
    <div class="assets__filterbar">
      <button
        type="button"
        class="assets__filter-btn"
        :class="{ 'assets__filter-btn--on': filterOpen || activeFilterCount > 0 }"
        :aria-expanded="filterOpen"
        :title="`${activeOwnerLabel} · ${activeFilterLabel}（点击筛选）`"
        @click="filterOpen = !filterOpen"
      >
        <i class="i i--filter" />
        <span class="assets__filter-summary">{{ activeOwnerLabel }} · {{ activeFilterLabel }}</span>
        <span v-if="activeFilterCount" class="assets__filter-count">{{ activeFilterCount }}</span>
        <i class="i i--caret assets__filter-caret" :class="{ 'assets__filter-caret--open': filterOpen }" />
      </button>
      <button type="button" class="assets__refresh" :disabled="loading" title="刷新" @click="load(offset)">
        <i class="i i--restore" />
      </button>

      <div v-if="filterOpen" class="assets__filter-pop">
        <div class="assets__filter-group">
          <div class="assets__filter-label">归属</div>
          <button
            v-for="o in OWNERS"
            :key="o.value"
            type="button"
            class="assets__option"
            :class="{ 'assets__option--on': assetOwner === o.value }"
            :disabled="loading"
            @click="changeOwner(o.value); filterOpen = false"
          >{{ o.label }}</button>
        </div>
        <div class="assets__filter-group">
          <div class="assets__filter-label">类型</div>
          <button
            v-for="f in FILTERS"
            :key="f.value"
            type="button"
            class="assets__option"
            :class="{ 'assets__option--on': assetType === f.value }"
            @click="changeFilter(f.value); filterOpen = false"
          >{{ f.label }}</button>
        </div>
        <button type="button" class="assets__filter-reset" @click="resetFilters">重置筛选</button>
      </div>
    </div>

    <!-- 超时/下载失败的导出任务不能靠「再来一次」解决：那是第二条付费任务。 -->
    <div v-if="resumable" class="assets__resume">
      <span class="assets__resume-text">
        上次导出超时或下载失败：任务已在 Studio 创建，可直接接回继续下载，<strong>不要重新导出</strong>。
      </span>
      <div class="assets__resume-actions">
        <n-button
          size="tiny"
          type="primary"
          :disabled="Boolean(busyId)"
          @click="runExport(resumable.projectId, resumable.studioJobId)"
        >
          {{ busyId ? busyLabel : '接回' }}
        </n-button>
        <n-button size="tiny" quaternary @click="resumable = null">忽略</n-button>
      </div>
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
      <n-button
        v-if="error.code === 'E_NOT_LOGGED_IN'"
        size="tiny"
        type="primary"
        @click="emit('need-login')"
      >
        去登录
      </n-button>
      <n-button v-else-if="error.retryable" size="tiny" @click="load(offset)">重试</n-button>
    </div>

    <div v-else-if="loadedOnce && !items.length" class="assets__state--empty">
      <div class="assets__ghost" aria-hidden="true">
        <div v-for="n in 16" :key="n" class="assets__ghost-card">
          <i class="i i--cube" />
          <span>待生成</span>
        </div>
      </div>
      <div class="assets__ghost-tip">
        <n-empty description="这个筛选下没有资产" size="small" />
        <p class="assets__ghost-hint">生成完成的模型会出现在这里 · 3D 预览请使用 3ds Max 视口</p>
      </div>
    </div>

    <ul v-else class="assets__list">
      <li v-for="item in items" :key="item.projectId" class="asset">
        <div class="asset__head">
          <span class="asset__name" :title="item.name">{{ item.name }}</span>
          <span class="asset__id">{{ item.shortId }}</span>
        </div>
        <div class="asset__row">
          <div class="asset__tags">
            <n-tag v-if="item.flags?.rigged" size="tiny" :bordered="false" type="success">已绑骨</n-tag>
            <n-tag v-if="item.flags?.textured" size="tiny" :bordered="false" type="info">已贴图</n-tag>
            <n-tag v-if="item.flags?.smartMesh" size="tiny" :bordered="false">智能网格</n-tag>
            <n-tag v-if="item.flags?.segmented" size="tiny" :bordered="false" type="warning">已分段</n-tag>
            <n-tag v-if="item.rigType" size="tiny" :bordered="false" type="warning">{{ item.rigType }}</n-tag>
          </div>
          <!-- 付费入口：必须点确认框，不在任何自动流程里被调用。 -->
          <n-button
            size="tiny"
            type="primary"
            ghost
            :loading="busyId === item.projectId"
            :disabled="Boolean(busyId) && busyId !== item.projectId"
            @click="confirmExport(item)"
          >
            {{ busyId === item.projectId ? busyLabel : '导出并导入' }}
          </n-button>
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
/* 官网右面板资产页：size-26.5 = 106px 卡片网格 + 圆角 12px + 半透明层。
   11-16 五次口径：筛选 UI 改为一行下拉；load / export / resume 业务链路一行未动。 */
.assets { display: flex; flex-direction: column; flex: 1; min-height: 0; gap: 10px; color: var(--ws-text); }
/* 11-16：7 项筛选收成一行下拉，常驻仅 26~28px；选项浮层按需展开。
   原来的 .assets__owners / .tab / .assets__filters / .chip 多行 chips 已废弃。 */
.assets__filterbar { position: relative; display: flex; align-items: center; gap: 4px; flex: none; }
.assets__filter-btn {
  flex: 1; min-width: 0; height: 28px; padding: 0 8px;
  display: flex; align-items: center; gap: 4px;
  border: 1px solid var(--ws-white-10); background: var(--ws-white-5);
  color: var(--ws-text-2); border-radius: 999px; font-size: var(--ws-fs-xs);
}
.assets__filter-btn:hover { background: var(--ws-white-10); }
.assets__filter-btn--on { color: var(--ws-yellow); border-color: rgba(249, 207, 0, .45); }
.assets__filter-btn .i { font-size: 12px; flex: none; }
.assets__filter-summary {
  flex: 1; min-width: 0; text-align: left;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.assets__filter-count {
  flex: none; min-width: 14px; height: 14px; line-height: 14px;
  border-radius: 999px; background: var(--ws-yellow); color: #000;
  font-size: 9px; text-align: center;
}
.assets__filter-caret { transition: transform .2s ease-out; }
.assets__filter-caret--open { transform: rotate(180deg); }
.assets__refresh {
  flex: none; width: 26px; height: 26px; border: 1px solid var(--ws-white-10);
  background: var(--ws-white-5); color: var(--ws-text-3); border-radius: 50%;
  display: flex; align-items: center; justify-content: center; font-size: 12px;
}
.assets__refresh:hover:not(:disabled) { color: var(--ws-text); background: var(--ws-white-10); }
.assets__refresh:disabled { opacity: .5; }
.assets__filter-pop {
  position: absolute; top: calc(100% + 4px); left: 0; right: 0; z-index: 20;
  max-height: min(320px, 60vh); overflow-y: auto;
  background: var(--ws-gray-3); border: 1px solid var(--ws-white-20);
  border-radius: var(--ws-r-card); box-shadow: 0 12px 30px rgba(0, 0, 0, .6);
  padding: 8px; display: flex; flex-direction: column; gap: 8px;
}
.assets__filter-group { display: flex; flex-direction: column; gap: 2px; }
.assets__filter-label { font-size: 9px; color: var(--ws-text-4); padding: 0 6px 2px; }
.assets__option {
  width: 100%; text-align: left; border: 0; background: transparent;
  color: var(--ws-text-2); font-size: var(--ws-fs-xs); line-height: 24px;
  padding: 0 6px; border-radius: 6px;
}
.assets__option:hover:not(:disabled) { background: var(--ws-white-10); color: var(--ws-text); }
.assets__option--on { background: var(--ws-yellow); color: #000; font-weight: 700; }
.assets__option:disabled { opacity: .5; }
.assets__filter-reset {
  width: 100%; border: 1px solid var(--ws-white-10); background: var(--ws-white-5);
  color: var(--ws-text-3); border-radius: 6px; font-size: 9px; line-height: 22px;
}
.assets__filter-reset:hover { color: var(--ws-text); }
.assets__resume {
  padding: 8px; border-radius: var(--ws-r-control);
  background: rgba(249, 207, 0, .1); border: 1px solid rgba(249, 207, 0, .35);
}
.assets__resume-text { font-size: var(--ws-fs-xs); color: var(--ws-text-2); line-height: 1.6; }
.assets__resume-actions { display: flex; gap: 6px; margin-top: 6px; }
.assets__state { display: flex; align-items: center; justify-content: center; gap: 8px; padding: 16px 0; }
.assets__state--empty { position: relative; flex: 1; min-height: 320px; }
.assets__muted { color: var(--ws-text-3); font-size: var(--ws-fs-xs); }
.assets__error {
  padding: 8px; border-radius: var(--ws-r-control);
  background: rgba(255, 62, 62, .12); border: 1px solid rgba(255, 62, 62, .35);
}
.assets__err-title { margin: 0 0 4px; font-size: var(--ws-fs-xs); color: var(--ws-red); font-weight: 700; }
.assets__err-msg { margin: 0; font-size: var(--ws-fs-xs); color: var(--ws-text-2); word-break: break-all; }
.assets__err-hint { margin: 4px 0 0; font-size: var(--ws-fs-xs); color: var(--ws-text-3); }
.assets__list {
  list-style: none; margin: 0; padding: 0;
  display: grid; grid-template-columns: repeat(auto-fill, minmax(106px, 1fr)); gap: 12px;
  align-content: start;
}
.asset {
  height: 106px; border-radius: var(--ws-r-card);
  border: 1px solid var(--ws-white-10); background: var(--ws-gray-2);
  padding: 8px; display: flex; flex-direction: column; gap: 4px; overflow: hidden;
}
.asset__head { display: flex; align-items: baseline; justify-content: space-between; gap: 4px; min-width: 0; }
.asset__name {
  font-size: var(--ws-fs-xs); color: var(--ws-text);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.asset__id { font-size: var(--ws-fs-xs); color: var(--ws-text-4); flex: none; }
.asset__row { margin-top: auto; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.asset__tags { display: flex; flex-wrap: wrap; gap: 2px; max-height: 20px; overflow: hidden; }
.asset__row .n-button { font-size: var(--ws-fs-xs); }
.assets__foot { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.assets__range { font-size: var(--ws-fs-xs); color: var(--ws-text-3); }
.assets__pager { display: flex; gap: 4px; }

/* 空态也铺满：官网 106px 正方形骨架卡 + 说明区吃掉剩余高度（script 零改动） */
.assets__state--empty {
  position: relative; flex: 1; min-height: 320px;
  display: flex; flex-direction: column; gap: 12px;
}
.assets__ghost {
  flex: none; display: grid; gap: 12px;
  grid-template-columns: repeat(auto-fill, minmax(106px, 1fr));
  grid-auto-rows: 106px;
}
.assets__ghost-card {
  border: 1px dashed rgba(255,255,255,.12); border-radius: var(--ws-r-card);
  background: rgba(255,255,255,.028); color: var(--ws-text-4);
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
  font-size: 9px;
}
.assets__ghost-card .i { font-size: 22px; opacity: .45; }
.assets__ghost-tip {
  flex: 1; min-height: 90px; display: flex; flex-direction: column;
  align-items: center; justify-content: center; gap: 8px;
  border: 1px dashed rgba(255,255,255,.12); border-radius: var(--ws-r-card);
  background: rgba(255,255,255,.02);
}
.assets__ghost-hint { margin: 0; font-size: var(--ws-fs-xs); color: var(--ws-text-4); text-align: center; }
@media (max-width: 700px) {
  /* 抽屉只有 2 列：少放几张，让「没有资产」的提示区留在首屏内 */
  .assets__ghost-card:nth-child(n+9) { display: none; }
}

/* 11-16：资产库收窄为 124px 单列侧栏；筛选条同步压到 26px。
   <701px 是 360px 覆盖式抽屉，保持原来的多列布局。 */
@media (min-width: 701px) {
  .assets { gap: 8px; }
  .assets__filter-btn { height: 26px; padding: 0 5px; gap: 2px; font-size: 9px; }
  .assets__filter-btn .i { font-size: 10px; }
  .assets__refresh { width: 22px; height: 22px; font-size: 10px; }
  .assets__filter-pop { padding: 6px; gap: 6px; }
  .assets__option { font-size: 9px; line-height: 22px; }
  .assets__list { grid-template-columns: 1fr; gap: 8px; }
  .asset { height: 96px; padding: 6px; }
  .asset__id { display: none; }
  .assets__ghost { grid-template-columns: 1fr; grid-auto-rows: 88px; gap: 8px; }
  .assets__ghost-card:nth-child(n+4) { display: none; }
  .assets__state--empty { min-height: 0; gap: 8px; }
  .assets__ghost-tip { min-height: 100px; padding: 6px; }
  .assets__ghost-hint { font-size: 9px; line-height: 1.5; }
  .assets__foot { flex-wrap: wrap; gap: 4px; }
  .assets__error { padding: 6px; }
  .assets__resume { padding: 6px; }
}
</style>
