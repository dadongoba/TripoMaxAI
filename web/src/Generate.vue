<script setup lang="ts">
import { computed, h, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import {
  NButton,
  NEmpty,
  NInput,
  NInputNumber,
  NProgress,
  NSelect,
  NSpin,
  NSwitch,
  NTag,
  useDialog,
  useMessage,
} from 'naive-ui'
import { invoke, type JobProgress } from './host/bridge'
import { MODEL_TABS, MODEL_INPUTS } from './studio/catalog'

/**
 * M3b 文生模型。
 *
 * 关键设计：**提交与等待分离**。
 * 生成要几分钟，如果把它塞进一个 job 里等，面板一刷新用户就失去句柄。
 * 这里提交完只拿到 localJobId，之后每 3 秒问一次状态；任务记录在 Studio 侧落盘，
 * 重开面板后，未终态任务可在「待接回任务」里继续跟踪（不重复提交）。
 *
 * 两个付费点，两个确认框：
 *  1. 生成（model.generate）—— 提交即计费
 *  2. 导出（model.export）—— 生成成功后另计费
 * 不能用「刚才已经同意生成了」把第二步省略掉。
 */

const emit = defineEmits<{
  (e: 'region', value: string): void
  (e: 'need-login'): void
}>()

const dialog = useDialog()
const message = useMessage()

interface Versions {
  versions: string[]
  labels: Record<string, string>
  defaultVersion: string
  pollSeconds: number
}

interface JobSummary {
  localJobId: string
  kind: string
  stage: string
  percent: number | null
  statuses: string[]
  projectId: string
  modelVersion: string
  prompt: string
  errorCode: string
  localFile: string
  updatedAt?: number
}

const VERSION_FALLBACK: Versions = {
  versions: ['v3.1-20260211'],
  labels: { 'v3.1-20260211': 'H3.1（默认）' },
  defaultVersion: 'v3.1-20260211',
  pollSeconds: 3,
}

const prompt = ref('')
// 增强按钮：官方免费 GET。真机该服务当前返回 400/2005，所以设计成「失败不覆盖原文」，
// 并保留一键撤销——不能让用户因为点了一个辅助按钮丢掉自己写的提示词。
const enhancing = ref(false)
const undoPrompt = ref<string | null>(null)
const version = ref(VERSION_FALLBACK.defaultVersion)
const autoFace = ref(true)
const faceLimit = ref(30000)
const texture = ref(true)
const quad = ref(false)
const quality = ref('standard')
const versions = ref<Versions>(VERSION_FALLBACK)

const submitting = ref(false)
const exporting = ref(false)
// 导出阶段的黑盒问题：服务端烘焙 FBX 真机实测 45s–146s 波动，用户看不到进度
// 会以为卡死。这里把阶段文案 + 计时常驻在任务卡里，不再是「点了没反应」。
const exportPhase = ref('')
const exportElapsed = ref(0)
let exportTick: ReturnType<typeof setInterval> | undefined
let exportStartedAt = 0

const EXPORT_PHASE_LABEL: Record<string, string> = {
  submitting: '提交导出任务',
  submitted: 'Studio 排队中',
  exporting: 'Studio 烘焙 FBX（通常 1–3 分钟，受服务端负载影响）',
  downloading: '下载结果文件',
  reused: '复用已有导出文件，跳过烘焙与下载',
  downloaded: '下载完成',
  importing: '导入 3ds Max',
}

function startExportFeedback() {
  exportStartedAt = Date.now()
  exportElapsed.value = 0
  exportPhase.value = EXPORT_PHASE_LABEL.submitting
  if (exportTick) clearInterval(exportTick)
  exportTick = setInterval(() => {
    exportElapsed.value = Math.round((Date.now() - exportStartedAt) / 1000)
  }, 1000)
}

function stopExportFeedback() {
  if (exportTick) clearInterval(exportTick)
  exportTick = undefined
  exportPhase.value = ''
}

function setExportPhase(phase: string) {
  exportPhase.value = EXPORT_PHASE_LABEL[phase] ?? phase
}
const active = ref<JobSummary | null>(null)
const jobs = ref<JobSummary[]>([])
const jobListLoading = ref(false)
const error = ref<{ code: string; message: string; detail?: Record<string, unknown> } | null>(null)
const elapsed = ref(0)
const tracked = ref(true)

let pollTimer: ReturnType<typeof setTimeout> | undefined
let tickTimer: ReturnType<typeof setInterval> | undefined
const POLL_LIMIT_MS = 30 * 60 * 1000
let pollStartedAt = 0

const STAGE_LABEL: Record<string, string> = {
  submitting: '提交中',
  submitted: '已受理',
  queued: '排队中',
  running: '生成中',
  success: '已生成',
  failed: '失败',
  expired: '已过期',
  banned: '被拒绝',
  cancelled: '已取消',
  submission_unknown: '结果未知',
}

const TERMINAL = new Set(['success', 'failed', 'expired', 'banned', 'cancelled', 'canceled'])
const BLOCKED = new Set(['failed', 'expired', 'banned', 'cancelled', 'canceled', 'submission_unknown'])

const versionOptions = computed(() =>
  versions.value.versions.map((value) => ({
    label: versions.value.labels[value] ?? value,
    value,
  })),
)

const qualityOptions = [
  { label: '标准', value: 'standard' },
  { label: '精细（更慢）', value: 'detailed' },
]

/**
 * 积分预估：来自 Studio 前端常量价格表（2026-11-14 bundle 考察）。
 * GenerateBase 15 / GenerateBaseNexus(P1) 35 / GenerateBaseNexusV2(P2) 100，
 * 附加项：Quad +5、几何精细 +15、带贴图 +10。官方按钮价格是前端组合算的，
 * 后端最终计费为准——所以这里只叫「预计」，不承诺精确值。
 */
const BASE_PRICE: Record<string, number> = {
  'v3.1-20260211': 15,
  'v3.0-20250812': 15,
  'Nexus-v2.0-20260801': 100,
  'Nexus-v1.0-20260214': 35,
}
const ADDON_QUAD = 5
const ADDON_DETAILED_GEOMETRY = 15
const ADDON_TEXTURE = 10

const VERSION_HINT: Record<string, string> = {
  'v3.1-20260211': '最高质量，预计等待更久',
  'v3.0-20250812': '快速且均衡',
  'Nexus-v2.0-20260801': '智能网格 P2.0：四边面 + 可编辑',
  'Nexus-v1.0-20260214': '智能网格 P1.0：快速，不支持四边面',
}

const creditEstimate = computed(() => {
  let total = BASE_PRICE[version.value] ?? 15
  if (quad.value) total += ADDON_QUAD
  if (version.value === 'v3.1-20260211' && quality.value === 'detailed')
    total += ADDON_DETAILED_GEOMETRY
  if (texture.value) total += ADDON_TEXTURE
  return total
})

const versionHint = computed(() => VERSION_HINT[version.value] ?? '')

// 借鉴 SketchUp 桥接的 5 万面闸门：不拦截，只提醒（Max 里高面数导出导入都慢）。
const faceHint = computed(() =>
  !autoFace.value && faceLimit.value > 50000
    ? '面数超过 5 万时导出与导入会明显变慢；非必要建议控制在 5 万以内'
    : '',
)

const stageLabel = computed(() => STAGE_LABEL[active.value?.stage ?? ''] ?? active.value?.stage ?? '')
// 常驻「最近任务」列表已移除：只在存在非终态任务时才给出接回入口。
const resumableJobs = computed(() => jobs.value.filter((job) => !TERMINAL.has(job.stage)))
const isDone = computed(() => active.value?.stage === 'success')
const isBlocked = computed(() => BLOCKED.has(active.value?.stage ?? ''))
const percent = computed(() => active.value?.percent ?? 0)
const canSubmit = computed(
  () => prompt.value.trim().length > 0 && !submitting.value && !exporting.value,
)
const elapsedLabel = computed(() => {
  if (!active.value || TERMINAL.has(active.value.stage)) return ''
  const seconds = elapsed.value
  return seconds < 60 ? `已等待 ${seconds}s` : `已等待 ${Math.floor(seconds / 60)} 分 ${seconds % 60}s`
})
const emptyProgressHint = computed(() => {
  const stage = active.value?.stage ?? ''
  if (stage === 'queued') return '排队中：Studio 侧名额有限，空转一会儿是正常的'
  if (stage === 'running') return '生成中：这个阶段没有细粒度进度，任务仍在跑'
  return ''
})

function failMessage(err: unknown): string {
  const e = err as { code?: string; message?: string }
  const text = e?.message ?? String(err)
  if (e?.code === 'E_NOT_LOGGED_IN') return '登录已过期：面板里重新登录即可'
  if (e?.code === 'E_GENERATE_UNKNOWN')
    return `提交结果未知：请先到 Studio 官网核对是否已生成，不要重复提交（${text}）`
  return text
}

async function loadVersions() {
  try {
    const caps = await invoke<{ features?: { generation?: Versions } }>('app.capabilities')
    const gen = caps?.features?.generation
    if (gen?.versions?.length) versions.value = gen
  } catch {
    // 能力表拿不到不影响填写：沿用兜底版本，提交时数据层还会再校验一次。
  }
}

async function loadJobs() {
  jobListLoading.value = true
  try {
    const data = await invoke<{ jobs: JobSummary[] }>('model.jobs')
    jobs.value = (data?.jobs ?? []).filter((job) => job.kind === 'model')
  } catch (err) {
    // 列表失败不该盖掉正在跟踪的任务，静默即可；用户点生成仍会拿到真实错误。
    const e = err as { code?: string }
    if (e?.code === 'E_NOT_LOGGED_IN') emit('need-login')
  } finally {
    jobListLoading.value = false
  }
}

function stopPolling() {
  if (pollTimer) clearTimeout(pollTimer)
  if (tickTimer) clearInterval(tickTimer)
  pollTimer = undefined
  tickTimer = undefined
}

function startTicking() {
  if (tickTimer) clearInterval(tickTimer)
  pollStartedAt = Date.now()
  elapsed.value = 0
  tickTimer = setInterval(() => {
    elapsed.value = Math.round((Date.now() - pollStartedAt) / 1000)
  }, 1000)
}

function schedulePoll(jobId: string) {
  stopPolling()
  startTicking()
  const step = async () => {
    if (!tracked.value) return
    if (Date.now() - pollStartedAt > POLL_LIMIT_MS) {
      message.warning('已跟踪 30 分钟：任务仍在 Studio 侧跑，可以先关面板，稍后从「待接回任务」继续跟踪')
      stopPolling()
      return
    }
    try {
      const data = await invoke<JobSummary>('model.status', { localJobId: jobId })
      // 用户可能在这次请求飞行途中点了「停止跟踪」：定时器已清，不能再排新的。
      if (!tracked.value) return
      active.value = data
      if (TERMINAL.has(data.stage)) {
        stopPolling()
        if (data.stage === 'success') {
          message.success('生成完成，可以导出并导入 3ds Max')
          void loadJobs()
        } else {
          // banned = 内容安全策略拒绝，官方不提供免费重试，提示要说清楚原因。
          const hint =
            data.stage === 'banned' ? '：提示词可能触发内容安全策略，此类任务不可重试' : ''
          message.error(`生成未成功：${data.errorCode || data.stage}${hint}`, { duration: 8000 })
          void loadJobs()
        }
        return
      }
      pollTimer = setTimeout(step, versions.value.pollSeconds * 1000)
    } catch (err) {
      const e = err as { code?: string; retryable?: boolean; message?: string }
      if (e?.code === 'E_NOT_LOGGED_IN') {
        stopPolling()
        emit('need-login')
        return
      }
      // 查询失败不代表任务失败：Studio 卡一下很常见，隔久一点继续问。
      error.value = { code: e?.code ?? 'E_INTERNAL', message: e?.message ?? String(err) }
      pollTimer = setTimeout(step, Math.max(6000, versions.value.pollSeconds * 2000))
    }
  }
  void step()
}

function confirmGenerate() {
  if (!canSubmit.value) return
  const body = {
    prompt: prompt.value.trim(),
    modelVersion: version.value,
    faceLimit: autoFace.value ? 0 : Math.max(0, Math.round(faceLimit.value)),
    texture: texture.value,
    quad: quad.value,
    ...(version.value === 'v3.1-20260211' ? { geometryQuality: quality.value } : {}),
  }
  dialog.warning({
    title: '确认提交生成任务',
    content: () =>
      h('div', { style: 'line-height:1.75;font-size:13px;color:#f2f2f2' }, [
        h('p', { style: 'margin:0 0 6px;font-weight:500' }, body.prompt.slice(0, 60)),
        h(
          'p',
          { style: 'margin:0 0 6px' },
          `版本 ${versions.value.labels[body.modelVersion] ?? body.modelVersion}，目标面数 ${
            body.faceLimit ? body.faceLimit.toLocaleString() : '自动'
          }，预计消耗 ≈${creditEstimate.value} 积分（以官方计费为准）。`,
        ),
        h(
          'p',
          { style: 'margin:0 0 6px' },
          '提交后会创建一次真实的 Studio 生成任务，按生成次数消耗额度；提交即计费，不能撤销。',
        ),
        h(
          'p',
          { style: 'margin:0;color:#999999;font-size:12px' },
          '生成成功后若要把模型导进 3ds Max，导出会再单独确认一次。',
        ),
      ]),
    positiveText: '确认生成',
    negativeText: '取消',
    onPositiveClick: () => {
      void runGenerate(body)
    },
  })
}

async function runGenerate(body: Record<string, unknown>) {
  if (submitting.value) return
  submitting.value = true
  error.value = null
  tracked.value = true
  try {
    const job = await invoke<JobSummary>('model.generate', body, { jobTimeoutMs: 120000 })
    active.value = job
    if (job.stage === 'submission_unknown') {
      error.value = {
        code: 'E_GENERATE_UNKNOWN',
        message: '提交结果未知：请先到 Studio 核对，不要重复提交',
        detail: { localJobId: job.localJobId },
      }
      void loadJobs()
      return
    }
    message.success('已提交，正在生成…')
    schedulePoll(job.localJobId)
  } catch (err) {
    const e = err as { code?: string; message?: string; detail?: Record<string, unknown> }
    error.value = {
      code: e?.code ?? 'E_INTERNAL',
      message: e?.message ?? String(err),
      detail: e?.detail,
    }
    if (e?.code === 'E_NOT_LOGGED_IN') emit('need-login')
  } finally {
    submitting.value = false
  }
}

function confirmExport() {
  const job = active.value
  if (!job || job.stage !== 'success') return
  dialog.warning({
    title: '确认导出到 3ds Max',
    content: () =>
      h('div', { style: 'line-height:1.75;font-size:13px;color:#f2f2f2' }, [
        h('p', { style: 'margin:0 0 6px;font-weight:500' }, job.prompt.slice(0, 60) || job.localJobId),
        h(
          'p',
          { style: 'margin:0 0 6px' },
          '将创建一次真实的 Studio FBX 导出（3dsmax 预设 / 2K 贴图），可能消耗导出额度或计费。',
        ),
        h(
          'p',
          { style: 'margin:0;color:#999999;font-size:12px' },
          '导出失败不会自动重试，避免重复扣费；下载完成后自动导入当前场景。',
        ),
      ]),
    positiveText: '确认导出并导入',
    negativeText: '取消',
    onPositiveClick: () => {
      void runExport()
    },
  })
}

async function runExport() {
  const job = active.value
  if (!job || exporting.value) return
  exporting.value = true
  error.value = null
  startExportFeedback()
  try {
    const download = await invoke<{
      localFile: string
      bytes: number
      studioJobId: string
      reused?: boolean
    }>(
      'model.export',
      { localJobId: job.localJobId },
      {
        // 下载子进程窗口已放宽到 300s（贴图打包下载慢），外层 job 窗口要包得住它。
        jobTimeoutMs: 360000,
        onProgress: (p: JobProgress) => {
          if (typeof p.percent === 'number') job.percent = p.percent
          if (p.phase) setExportPhase(p.phase)
        },
      },
    )
    if (download.reused) message.success('复用已有导出文件，未重新烘焙或下载', { duration: 5000 })
    // asset.import 同步执行（pymxs 只能主线程），界面会短暂无响应，
    // 先让「导入 3ds Max」这行渲染出来，否则用户以为卡死了。
    setExportPhase('importing')
    await nextTick()
    const imported = await invoke<{ objectCount: number; names: string[] }>('asset.import', {
      path: download.localFile,
    })
    message.success(
      `已导入 ${imported.objectCount} 个对象：${imported.names.slice(0, 3).join('、') || '—'}`,
    )
    void loadJobs()
  } catch (err) {
    const e = err as { code?: string; message?: string }
    error.value = { code: e?.code ?? 'E_INTERNAL', message: e?.message ?? String(err) }
    if (e?.code === 'E_NOT_LOGGED_IN') emit('need-login')
    message.error(e?.message ?? String(err), { duration: 8000 })
  } finally {
    exporting.value = false
    stopExportFeedback()
  }
}

function resume(job: JobSummary) {
  tracked.value = true
  error.value = null
  active.value = job
  if (!TERMINAL.has(job.stage)) schedulePoll(job.localJobId)
  else stopPolling()
}

function stopTracking() {
  tracked.value = false
  stopPolling()
  message.info('已停止跟踪。任务仍在 Studio 侧继续，可在「待接回任务」里继续跟踪')
}

function reset() {
  stopPolling()
  active.value = null
  error.value = null
  tracked.value = true
}

// —— 设置自动记忆（对齐 Studio「我们会自动保存您的设置以便下次使用」）——
const SETTINGS_KEY = 'tripo.gen.settings.v1'

function saveSettings() {
  try {
    localStorage.setItem(
      SETTINGS_KEY,
      JSON.stringify({
        version: version.value,
        autoFace: autoFace.value,
        faceLimit: faceLimit.value,
        texture: texture.value,
        quad: quad.value,
        quality: quality.value,
      }),
    )
  } catch {
    // localStorage 不可用（嵌入环境限制）就退化为不记忆，不影响功能。
  }
}

function restoreSettings() {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY)
    if (!raw) return
    const s = JSON.parse(raw) as Partial<{
      version: string
      autoFace: boolean
      faceLimit: number
      texture: boolean
      quad: boolean
      quality: string
    }>
    if (typeof s.version === 'string' && versions.value.versions.includes(s.version))
      version.value = s.version
    if (typeof s.autoFace === 'boolean') autoFace.value = s.autoFace
    if (typeof s.faceLimit === 'number' && s.faceLimit >= 48 && s.faceLimit <= 150000)
      faceLimit.value = Math.round(s.faceLimit)
    if (typeof s.texture === 'boolean') texture.value = s.texture
    if (typeof s.quad === 'boolean') quad.value = s.quad
    if (s.quality === 'standard' || s.quality === 'detailed') quality.value = s.quality
  } catch {
    // 坏数据直接丢弃，用默认值。
  }
}

watch([version, autoFace, faceLimit, texture, quad, quality], saveSettings)

onMounted(() => {
  restoreSettings()
  void loadVersions()
  void loadJobs()
})

const canEnhance = computed(
  () =>
    prompt.value.trim().length > 0 &&
    !enhancing.value &&
    !submitting.value &&
    !exporting.value,
)

async function enhancePrompt() {
  if (!canEnhance.value) return
  const original = prompt.value
  enhancing.value = true
  try {
    const result = await invoke<{ prompt: string }>(
      'prompt.enhance',
      { prompt: prompt.value.trim() },
      { jobTimeoutMs: 60000 },
    )
    const enhanced = result?.prompt?.trim()
    if (!enhanced) {
      message.warning('官方未返回增强结果，原文保持不变')
      return
    }
    undoPrompt.value = original
    prompt.value = enhanced.slice(0, 1024)
    message.success('已用官方增强改写（免费，不消耗积分）')
  } catch (err) {
    const e = err as { code?: string; message?: string }
    // 不吞真实原因：后端已把官方 2005 翻成可读文案。原文一个字都不动。
    message.warning(e?.message ?? '官方提示词增强暂不可用，原文未改动', { duration: 8000 })
  } finally {
    enhancing.value = false
  }
}

function undoEnhance() {
  if (undoPrompt.value === null) return
  prompt.value = undoPrompt.value
  undoPrompt.value = null
  message.info('已还原原始描述')
}

// —— 工作台 1:1 复刻的纯 UI 状态：不进入任何 action payload ——
const modelTab = ref(0)       // 0 高精度模型(50) / 1 智能网格 P2.0(100)
const inputMode = ref(3)      // 0 单图 / 1 多视图 / 2 多图 / 3 文本（仅文本已接线）
const advancedOpen = ref(false)
const privacy = ref('public')
const subParts = ref(false)
const sub8k = ref(false)
const textureSize = ref('2K')
const staticSwitches = reactive({ hd: false, autofix: false, delight: false, pbr: false })

/** 官网有、R1 未接线的控件：点得到，但明确说明不会提交任何任务。 */
function showStaticHint(label: string) {
  message.info(`${label}：官网参数，R1 当前未接入该动作`, { duration: 3000 })
}

function selectInput(index: number) {
  inputMode.value = index
  if (index !== 3) showStaticHint(MODEL_INPUTS[index].label)
}

function selectTab(index: number) {
  modelTab.value = index
  if (index === 1) showStaticHint('智能网格 P2.0（Nexus 独立模型线）')
}

onUnmounted(() => {
  stopPolling()
  stopExportFeedback()
})
</script>

<template>
  <!-- 官网「模型」任务面板 1:1 结构：双页签 → 输入方式 → 通用设置 → 订阅专享 → AI 模型 → 主按钮 -->
  <div class="gm">
    <div class="ws-tabs" style="position: relative">
      <div class="ws-tabs__thumb" :style="{ transform: `translateX(${modelTab * 100}%)` }" />
      <button
        v-for="(tab, i) in MODEL_TABS" :key="tab.label" type="button"
        class="ws-tabs__btn" :class="{ 'ws-tabs__btn--on': modelTab === i }"
        @click="selectTab(i)"
      >
        {{ tab.label }} <span class="ws-tabs__price">⓿{{ tab.credits }}</span>
      </button>
    </div>

    <!-- 4 种输入方式（官网复用同一套图标横排） -->
    <div class="ws-inputs" style="position: relative; margin-bottom: 12px">
      <div class="ws-inputs__thumb" :style="{ transform: `translateX(${inputMode * 100}%)` }" />
      <button
        v-for="(mode, i) in MODEL_INPUTS" :key="mode.key" type="button"
        class="ws-inputs__btn" :class="{ 'ws-inputs__btn--on': inputMode === i }"
        :title="mode.label" @click="selectInput(i)"
      >
        <i class="i" :class="`i--${mode.icon}`" style="font-size: 16px" />
      </button>
    </div>

    <!-- 文本输入（唯一已接线的输入方式） -->
    <template v-if="inputMode === 3">
      <div class="ws-row" style="margin-bottom: 6px">
        <span class="ws-row__label">模型描述</span>
        <span class="ws-inline-actions" style="margin: 0; gap: 4px">
          <button type="button" class="ws-chip" :disabled="!canEnhance || enhancing" @click="enhancePrompt">
            {{ enhancing ? '增强中…' : '增强' }}
          </button>
          <button v-if="undoPrompt !== null" type="button" class="ws-chip" @click="undoEnhance">撤销</button>
          <span class="ws-row__value">{{ prompt.trim().length }} / 1024</span>
        </span>
      </div>
      <textarea
        v-model="prompt" class="ws-textarea" rows="3" maxlength="1024"
        placeholder="例如：一把带靠背的木椅，四条腿，简洁北欧风格"
      />
      <p class="ws-note">「T-套资 / 提示词增强」是官网同款辅助能力；官方免费 GET 当前返回 400/2005，失败时原文一字不改。</p>
    </template>
    <!-- 其余三种保留官网上传卡形态，明确未接线 -->
    <button v-else type="button" class="ws-upload" @click="showStaticHint(MODEL_INPUTS[inputMode].label)">
      <i class="i i--images" />
      <span class="ws-upload__title">上传</span>
      <span class="ws-upload__hint">JPG,PNG,WEBP<br />图片大小 ≤ 20MB</span>
    </button>

    <!-- 通用设置 → 弹出面板（官网是弹出层，不是内嵌展开） -->
    <div class="ws-section">
      <p class="ws-section__title">通用设置</p>
      <button type="button" class="ws-panel-link" :class="{ 'ws-panel-link--open': advancedOpen }" @click="advancedOpen = !advancedOpen">
        <span>几何与贴图</span><i class="i i--angle" />
      </button>
      <div v-if="advancedOpen" class="ws-advanced">
        <div class="ws-row">
          <span class="ws-row__label">超清几何精度</span>
          <button type="button" class="ws-switch" :class="{ 'ws-switch--on': staticSwitches.hd }" @click="staticSwitches.hd = !staticSwitches.hd; showStaticHint('超清几何精度')"><span class="ws-switch__dot" /></button>
        </div>
        <div class="ws-row">
          <span class="ws-row__label">AI补全 &amp; 3D增强</span>
          <button type="button" class="ws-switch" :class="{ 'ws-switch--on': staticSwitches.autofix }" @click="staticSwitches.autofix = !staticSwitches.autofix; showStaticHint('AI补全&3D增强')"><span class="ws-switch__dot" /></button>
        </div>
        <div class="ws-row">
          <span class="ws-row__label">贴图生成</span>
          <button type="button" class="ws-switch" :class="{ 'ws-switch--on': texture }" @click="texture = !texture"><span class="ws-switch__dot" /></button>
        </div>
        <div class="ws-row">
          <span class="ws-row__label">贴图质量</span>
          <select class="ws-select" v-model="textureSize" @change="showStaticHint('贴图质量')">
            <option>2K</option><option>4K</option><option>8K</option>
          </select>
        </div>
        <div class="ws-row">
          <span class="ws-row__label">去光处理</span>
          <button type="button" class="ws-switch" :class="{ 'ws-switch--on': staticSwitches.delight }" @click="staticSwitches.delight = !staticSwitches.delight; showStaticHint('去光处理')"><span class="ws-switch__dot" /></button>
        </div>
        <div class="ws-row">
          <span class="ws-row__label">PBR</span>
          <button type="button" class="ws-switch" :class="{ 'ws-switch--on': staticSwitches.pbr }" @click="staticSwitches.pbr = !staticSwitches.pbr; showStaticHint('PBR')"><span class="ws-switch__dot" /></button>
        </div>
        <div class="ws-row"><span class="ws-row__label">拓扑</span>
          <span class="ws-inline-actions" style="margin: 0">
            <button type="button" class="ws-chip" :class="{ 'ws-chip--on': quad }" @click="quad = true">四边面</button>
            <button type="button" class="ws-chip" :class="{ 'ws-chip--on': !quad }" @click="quad = false">三角面</button>
          </span>
        </div>
        <div>
          <div class="ws-row">
            <span class="ws-row__label">面数控制</span>
            <span class="ws-row__value">{{ autoFace ? '自动' : Math.round(faceLimit).toLocaleString() }}</span>
          </div>
          <button type="button" class="ws-chip" style="margin: 6px 0" @click="autoFace = !autoFace">{{ autoFace ? '自动面数：开' : '自动面数：关' }}</button>
          <input v-if="!autoFace" v-model.number="faceLimit" class="ws-range" type="number" min="48" max="150000" step="5000" />
        </div>
        <p class="ws-advanced__note">我们会自动保存您的设置以便下次使用。R1 实际提交的参数以当前会话为准，官方最终计费为准。</p>
      </div>
    </div>

    <!-- 订阅专享（锁形分组） -->
    <div class="ws-section">
      <p class="ws-section__title"><i class="i i--subscribe" />订阅专享</p>
      <div class="ws-advanced" style="margin-top: 0">
        <div class="ws-row"><span class="ws-row__label">分部件生成 <span class="ws-badge">New</span></span>
          <button type="button" class="ws-switch" :class="{ 'ws-switch--on': subParts }" @click="subParts = !subParts; showStaticHint('分部件生成')"><span class="ws-switch__dot" /></button>
        </div>
        <div class="ws-row"><span class="ws-row__label">8K 贴图 <span class="ws-badge">New</span></span>
          <button type="button" class="ws-switch" :class="{ 'ws-switch--on': sub8k }" @click="sub8k = !sub8k; showStaticHint('8K 贴图')"><span class="ws-switch__dot" /></button>
        </div>
        <div class="ws-row"><span class="ws-row__label">模型私密性</span>
          <select class="ws-select" v-model="privacy" @change="showStaticHint('模型私密性')">
            <option value="public">公开</option><option value="sharing-only">仅分享</option><option value="private">私密</option>
          </select>
        </div>
      </div>
    </div>

    <!-- AI 模型 -->
    <div class="ws-section">
      <p class="ws-section__title">AI 模型</p>
      <select class="ws-select" style="width: 100%" v-model="version" :disabled="submitting">
        <option v-for="opt in versionOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
      </select>
      <p class="ws-note">{{ versionHint || '默认高质量模型' }} · 预计消耗 ≈{{ creditEstimate }} 积分（以官方计费为准）</p>
      <p v-if="faceHint" class="ws-warn">{{ faceHint }}</p>
    </div>

    <!-- 主按钮：官网固定在面板底部，这里 sticky 等价 -->
    <button
      type="button" class="ws-btn gm__submit"
      :disabled="!canSubmit || inputMode !== 3 || submitting"
      @click="confirmGenerate"
    >
      <i class="i i--speed-bolt" />
      {{ submitting ? '提交中…' : `生成模型 ⓿${modelTab === 0 ? 50 : 100}` }}
    </button>

    <!-- 任务卡：阶段 / 进度 / 秒表 / 导出二次确认 / 失败可接回 -->
    <div v-if="active" class="gm__job">
      <div class="ws-row">
        <span class="ws-row__label" style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap" :title="active.prompt">
          {{ active.prompt || active.localJobId.slice(0, 8) }}
        </span>
        <span class="ws-chip" style="cursor: default">{{ stageLabel }}</span>
      </div>
      <div v-if="!TERMINAL.has(active.stage)" class="gm__progress"><div :style="{ width: `${percent}%` }" /></div>
      <p v-if="emptyProgressHint" class="ws-note">{{ emptyProgressHint }}</p>
      <p v-if="elapsedLabel" class="ws-note">{{ elapsedLabel }}</p>
      <p v-if="isBlocked" class="ws-warn">
        任务未成功：{{ active.errorCode || active.stage }}{{ active.stage === 'banned' ? '（内容安全策略，不可重试）' : '' }}
      </p>
      <div v-if="exporting" class="ws-row"><span class="ws-row__value">{{ exportPhase || '处理中' }}</span><span class="ws-row__value">已等待 {{ exportElapsed }}s</span></div>
      <div class="ws-inline-actions">
        <button v-if="isDone" type="button" class="ws-btn ws-btn--purple" style="width: auto" :disabled="exporting" @click="confirmExport">
          {{ exporting ? '导出中…' : '导出并导入 Max' }}
        </button>
        <button v-if="!TERMINAL.has(active.stage)" type="button" class="ws-chip" @click="stopTracking">停止跟踪</button>
        <button v-else type="button" class="ws-chip" @click="reset">收起</button>
      </div>
    </div>

    <div v-if="error" class="ws-error">
      <p class="ws-error__code">{{ error.code }}</p>
      <p class="ws-error__msg">{{ failMessage(error) }}</p>
      <div class="ws-inline-actions">
        <button v-if="error.code === 'E_NOT_LOGGED_IN'" type="button" class="ws-chip" @click="emit('need-login')">去登录</button>
        <button v-else-if="error.code === 'E_GENERATE_UNKNOWN'" type="button" class="ws-chip" @click="loadJobs">刷新任务状态</button>
      </div>
    </div>

    <!-- 常驻「最近任务」已移除：生成结果统一进资产库。仅未终态任务按需出现，
         接回只恢复跟踪，不重新提交，因此不会产生第二条付费任务。 -->
    <div v-if="resumableJobs.length" class="ws-section gm__resume">
      <div class="ws-row">
        <p class="ws-section__title" style="margin: 0">待接回任务</p>
        <button type="button" class="ws-chip" :disabled="jobListLoading" @click="loadJobs">刷新</button>
      </div>
      <div v-for="job in resumableJobs" :key="job.localJobId" class="ws-dcc">
        <div style="flex: 1; min-width: 0">
          <div class="ws-row__label" style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap">{{ job.prompt || job.localJobId.slice(0, 8) }}</div>
          <div class="ws-row__value">{{ STAGE_LABEL[job.stage] ?? job.stage }}</div>
        </div>
        <button type="button" class="ws-chip" @click="resume(job)">接回</button>
      </div>
    </div>

    <!-- 「结果进资产库」说明常驻在任务面板标题下方（TaskPanel.vue），
         放在滚动区会被底部 sticky 主按钮压住。 -->
  </div>
</template>

<style scoped>
.gm { display: flex; flex-direction: column; padding-bottom: 52px; }
.gm__submit {
  order: 99;                 /* 官网主按钮固定在任务面板底部，排在任务列表之后 */
  position: sticky; bottom: 0; z-index: 3;
  margin-top: 16px; box-shadow: 0 6px 18px rgba(0, 0, 0, .5);
}
.gm__job {
  margin-top: 12px; padding: 10px; border-radius: var(--ws-r-control);
  background: var(--ws-white-5); border: 1px solid var(--ws-white-10);
  display: flex; flex-direction: column; gap: 8px;
}
.gm__progress { height: 4px; border-radius: 999px; background: var(--ws-white-10); overflow: hidden; }
.gm__progress > div { height: 100%; background: var(--ws-yellow); transition: width .3s ease-out; }
.gm .ws-note { margin-top: 4px; }
.gm .ws-section { margin-top: 12px; }
/* 禁用态改实心：sticky 主按钮在矮窗口下压住尾部文字时不出现半透明叠字 */
.gm__submit:disabled { background: #303235; color: var(--ws-text-3); }
.gm__resume .ws-dcc { margin-top: 6px; }
</style>
