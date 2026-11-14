<script setup lang="ts">
import { computed, h, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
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

/**
 * M3b 文生模型。
 *
 * 关键设计：**提交与等待分离**。
 * 生成要几分钟，如果把它塞进一个 job 里等，面板一刷新用户就失去句柄。
 * 这里提交完只拿到 localJobId，之后每 3 秒问一次状态；任务记录在 Studio 侧落盘，
 * 重开面板能从「最近任务」里找回来继续看。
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
      message.warning('已跟踪 30 分钟：任务仍在 Studio 侧跑，可以先关面板，稍后从「最近任务」接回')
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
      h('div', { style: 'line-height:1.75;font-size:13px;color:#3b4252' }, [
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
          { style: 'margin:0;color:#8b8178;font-size:12px' },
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
      h('div', { style: 'line-height:1.75;font-size:13px;color:#3b4252' }, [
        h('p', { style: 'margin:0 0 6px;font-weight:500' }, job.prompt.slice(0, 60) || job.localJobId),
        h(
          'p',
          { style: 'margin:0 0 6px' },
          '将创建一次真实的 Studio FBX 导出（3dsmax 预设 / 2K 贴图），可能消耗导出额度或计费。',
        ),
        h(
          'p',
          { style: 'margin:0;color:#8b8178;font-size:12px' },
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
  message.info('已停止跟踪。任务仍在 Studio 侧继续，稍后可从「最近任务」接回')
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

onUnmounted(() => {
  stopPolling()
  stopExportFeedback()
})
</script>

<template>
  <section class="gen">
    <div class="gen__field">
      <div class="gen__label">
        <span>模型描述</span>
        <span class="gen__label-actions">
          <span class="gen__muted">{{ prompt.trim().length }} / 1024</span>
          <n-button
            size="tiny"
            quaternary
            :loading="enhancing"
            :disabled="!canEnhance"
            @click="enhancePrompt"
          >
            增强
          </n-button>
          <n-button v-if="undoPrompt !== null" size="tiny" quaternary @click="undoEnhance">
            撤销
          </n-button>
        </span>
      </div>
      <n-input
        v-model:value="prompt"
        type="textarea"
        size="small"
        :autosize="{ minRows: 2, maxRows: 4 }"
        :maxlength="1024"
        placeholder="例如：一把带靠背的木椅，四条腿，简洁北欧风格"
      />
      <p class="gen__muted gen__hint">
        「增强」调用官方免费能力，不消耗积分；服务不可用时原文不变。
      </p>
    </div>

    <div class="gen__row">
      <n-select
        v-model:value="version"
        size="small"
        :options="versionOptions"
        :disabled="submitting"
        style="flex: 1"
      />
      <n-select
        v-if="version === 'v3.1-20260211'"
        v-model:value="quality"
        size="small"
        :options="qualityOptions"
        :disabled="submitting"
        style="width: 110px"
      />
    </div>
    <p v-if="versionHint" class="gen__muted">
      {{ versionHint }} · 预计消耗 ≈ {{ creditEstimate }} 积分（以官方计费为准）
    </p>

    <div class="gen__row gen__row--opts">
      <label class="gen__opt">
        <n-switch v-model:value="autoFace" size="small" :disabled="submitting" />
        <span>自动面数</span>
      </label>
      <n-input-number
        v-if="!autoFace"
        v-model:value="faceLimit"
        size="small"
        :min="48"
        :max="150000"
        :step="5000"
        style="width: 110px"
      />
      <label class="gen__opt">
        <n-switch v-model:value="texture" size="small" :disabled="submitting" />
        <span>贴图</span>
      </label>
      <label class="gen__opt">
        <n-switch v-model:value="quad" size="small" :disabled="submitting" />
        <span>四边面</span>
      </label>
    </div>
    <p v-if="faceHint" class="gen__warn">{{ faceHint }}</p>

    <n-button
      size="small"
      type="primary"
      block
      :loading="submitting"
      :disabled="!canSubmit"
      @click="confirmGenerate"
    >
      {{ submitting ? '提交中…' : `生成模型 ≈${creditEstimate} 积分` }}
    </n-button>

    <!-- 正在跟踪的任务：进度 + 结果。停止跟踪只停前端轮询，任务照跑。 -->
    <div v-if="active" class="gen__job">
      <div class="gen__job-head">
        <span class="gen__job-prompt" :title="active.prompt">
          {{ active.prompt || active.localJobId.slice(0, 8) }}
        </span>
        <n-tag
          size="tiny"
          :bordered="false"
          :type="isDone ? 'success' : isBlocked ? 'error' : 'info'"
        >
          {{ stageLabel }}
        </n-tag>
      </div>

      <n-progress
        v-if="!TERMINAL.has(active.stage)"
        type="line"
        :percentage="percent"
        :height="6"
        :show-indicator="false"
        :status="percent > 0 ? 'info' : 'default'"
      />
      <p v-if="emptyProgressHint" class="gen__muted">{{ emptyProgressHint }}</p>
      <p v-if="elapsedLabel" class="gen__muted">{{ elapsedLabel }}</p>

      <p v-if="isBlocked" class="gen__err">
        任务未成功：{{ active.errorCode || active.stage
        }}{{ active.stage === 'banned' ? '（提示词可能触发内容安全策略，不可重试）' : '' }}
      </p>

      <div v-if="exporting" class="gen__export-progress">
        <span>{{ exportPhase || '处理中' }}</span>
        <span class="gen__muted">已等待 {{ exportElapsed }}s</span>
      </div>

      <div class="gen__job-actions">
        <n-button
          v-if="isDone"
          size="small"
          type="primary"
          :loading="exporting"
          @click="confirmExport"
        >
          {{ exporting ? '导出中…' : '导出并导入 Max' }}
        </n-button>
        <n-button
          v-if="!TERMINAL.has(active.stage)"
          size="tiny"
          quaternary
          @click="stopTracking"
        >
          停止跟踪
        </n-button>
        <n-button v-else size="tiny" quaternary @click="reset">收起</n-button>
      </div>
    </div>

    <div v-if="error" class="gen__error">
      <p class="gen__err-title">{{ error.code }}</p>
      <p class="gen__err-msg">{{ failMessage(error) }}</p>
      <n-button v-if="error.code === 'E_NOT_LOGGED_IN'" size="tiny" type="primary" @click="emit('need-login')">
        去登录
      </n-button>
      <n-button
        v-else-if="error.code === 'E_GENERATE_UNKNOWN'"
        size="tiny"
        @click="loadJobs"
      >
        刷新最近任务
      </n-button>
    </div>

    <div class="gen__list-head">
      <span class="gen__label">最近任务</span>
      <n-button size="tiny" quaternary :loading="jobListLoading" @click="loadJobs">刷新</n-button>
    </div>

    <div v-if="jobListLoading && !jobs.length" class="gen__state">
      <n-spin size="small" />
      <span class="gen__muted">读取任务记录…</span>
    </div>
    <n-empty v-else-if="!jobs.length" description="还没有生成任务" size="small" />
    <ul v-else class="gen__jobs">
      <li v-for="job in jobs" :key="job.localJobId" class="gen__job-row">
        <div class="gen__job-main">
          <span class="gen__job-prompt" :title="job.prompt">
            {{ job.prompt || job.localJobId.slice(0, 8) }}
          </span>
          <span class="gen__muted">{{ job.localJobId.slice(0, 8) }}</span>
        </div>
        <div class="gen__job-side">
          <n-tag
            size="tiny"
            :bordered="false"
            :type="job.stage === 'success' ? 'success' : BLOCKED.has(job.stage) ? 'error' : 'info'"
          >
            {{ STAGE_LABEL[job.stage] ?? job.stage }}
          </n-tag>
          <n-button size="tiny" quaternary @click="resume(job)">查看</n-button>
        </div>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.gen {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.gen__field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.gen__label {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: #4b5563;
}

.gen__row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.gen__row--opts {
  flex-wrap: wrap;
  gap: 10px;
}

.gen__opt {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: #4b5563;
}

.gen__export-progress {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  padding: 5px 8px;
  border-radius: 4px;
  background: rgba(128, 140, 160, 0.12);
  margin: 2px 0;
}

.gen__label-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.gen__hint {
  margin-top: 3px;
}

.gen__muted {
  color: #9aa1ab;
  font-size: 11px;
  margin: 0;
}

.gen__warn {
  color: #b7791f;
  font-size: 11px;
  margin: 0;
  line-height: 1.5;
}

.gen__job {
  border: 1px solid #e8ebf0;
  background: #fff;
  border-radius: 6px;
  padding: 8px 9px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.gen__job-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.gen__job-prompt {
  font-size: 12px;
  color: #1f2329;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.gen__job-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.gen__error {
  border: 1px solid #f5c2c0;
  background: #fff5f4;
  border-radius: 6px;
  padding: 8px 10px;
}

.gen__err-title {
  margin: 0 0 2px;
  font-size: 12px;
  font-weight: 500;
  color: #c0392b;
}

.gen__err-msg {
  margin: 0 0 6px;
  font-size: 12px;
  color: #7a3a33;
  line-height: 1.6;
  word-break: break-word;
}

.gen__err {
  margin: 0;
  font-size: 12px;
  color: #c0392b;
}

.gen__list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 2px;
}

.gen__state {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 0;
}

.gen__jobs {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.gen__job-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  border: 1px solid #eef0f4;
  background: #fff;
  border-radius: 6px;
  padding: 5px 8px;
}

.gen__job-main {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.gen__job-side {
  display: flex;
  flex: none;
  align-items: center;
  gap: 4px;
}
</style>
