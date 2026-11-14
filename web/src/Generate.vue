<script setup lang="ts">
import { computed, h, onMounted, onUnmounted, ref } from 'vue'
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
const version = ref(VERSION_FALLBACK.defaultVersion)
const autoFace = ref(true)
const faceLimit = ref(30000)
const texture = ref(true)
const quad = ref(false)
const quality = ref('standard')
const versions = ref<Versions>(VERSION_FALLBACK)

const submitting = ref(false)
const exporting = ref(false)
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
          message.error(`生成未成功：${data.errorCode || data.stage}`, { duration: 8000 })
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
          }。`,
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
  try {
    const download = await invoke<{ localFile: string; bytes: number; studioJobId: string }>(
      'model.export',
      { localJobId: job.localJobId },
      {
        jobTimeoutMs: 300000,
        onProgress: (p: JobProgress) => {
          if (typeof p.percent === 'number') job.percent = p.percent
          if (p.phase === 'downloading') message.info('下载结果文件…')
        },
      },
    )
    // asset.import 同步执行（pymxs 只能主线程），界面会短暂无响应，先给一句提示。
    message.info('导入 3ds Max…')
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

onMounted(() => {
  void loadVersions()
  void loadJobs()
})

onUnmounted(stopPolling)
</script>

<template>
  <section class="gen">
    <div class="gen__field">
      <div class="gen__label">
        <span>模型描述</span>
        <span class="gen__muted">{{ prompt.trim().length }} / 1024</span>
      </div>
      <n-input
        v-model:value="prompt"
        type="textarea"
        size="small"
        :autosize="{ minRows: 2, maxRows: 4 }"
        :maxlength="1024"
        placeholder="例如：一把带靠背的木椅，四条腿，简洁北欧风格"
      />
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

    <n-button
      size="small"
      type="primary"
      block
      :loading="submitting"
      :disabled="!canSubmit"
      @click="confirmGenerate"
    >
      {{ submitting ? '提交中…' : '生成模型' }}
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
        任务未成功：{{ active.errorCode || active.stage }}
      </p>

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

.gen__muted {
  color: #9aa1ab;
  font-size: 11px;
  margin: 0;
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
