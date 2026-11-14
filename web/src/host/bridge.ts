/**
 * 宿主桥：唯一与 Python 通信的出口。
 * 约定见 docs/UI-INTEGRATION.md 第 7 节：
 *   invoke({ action, payload }) -> { ok, data | error, jobId? }
 */

export interface HostError {
  code: string
  message: string
  retryable?: boolean
  /** 结构化补充信息（如超时任务的 studioJobId），用于给出可操作的下一步。 */
  detail?: Record<string, unknown>
}

export interface Envelope<T = unknown> {
  ok: boolean
  data?: T
  jobId?: string
  error?: HostError
}

export class BridgeError extends Error {
  readonly code: string
  readonly retryable: boolean
  readonly detail: Record<string, unknown>

  constructor(
    code: string,
    message: string,
    retryable = false,
    detail: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = 'BridgeError'
    this.code = code
    this.retryable = retryable
    this.detail = detail
  }
}

type EventListener = (payload: unknown) => void
type ReadyListener = () => void

export interface JobProgress {
  jobId: string
  phase?: string
  stage?: string
  percent?: number
  bytes?: number
  studioJobId?: string
}

export interface InvokeOptions {
  /**
   * job 等待上限。默认 45s 够列表用，但导出要提交 + 排队 + 烘焙贴图，
   * 后端最长等 240s——前端不能比后端先放弃，否则用户看到假超时。
   */
  jobTimeoutMs?: number
  onProgress?: (progress: JobProgress) => void
}

// 慢动作（assets.list 等）的等待上限：CDP 往返正常在 1s 内，45s 足够兜住冷启动。
const JOB_TIMEOUT_MS = 45000
// 桥未就绪时的等待上限：页面 JS 会早于 bind_api 存活，直接抛错等于把
// "还没好" 误判成 "坏了"（真机 E_BRIDGE_MISSING 就是这么来的）。
const READY_WAIT_MS = 10000

const eventListeners = new Map<string, Set<EventListener>>()
const readyListeners = new Set<ReadyListener>()

let hostReadyFlag = false

export function isHostReady(): boolean {
  return hostReadyFlag
}

export function onHostReady(listener: ReadyListener): () => void {
  if (hostReadyFlag) {
    queueMicrotask(listener)
    return () => undefined
  }
  readyListeners.add(listener)
  return () => readyListeners.delete(listener)
}

export function onHostEvent(name: string, listener: EventListener): () => void {
  const bucket = eventListeners.get(name) ?? new Set<EventListener>()
  bucket.add(listener)
  eventListeners.set(name, bucket)
  return () => bucket.delete(listener)
}

/** 等 hostReady（Python 侧 bind_api 成功后才推），超时则明确报错。 */
export function waitForHostReady(timeoutMs = READY_WAIT_MS): Promise<void> {
  if (hostReadyFlag) return Promise.resolve()
  return new Promise<void>((resolve, reject) => {
    let off = () => undefined as void
    const timer = setTimeout(() => {
      off()
      reject(
        new BridgeError('E_BRIDGE_TIMEOUT', `${timeoutMs}ms 内未收到 hostReady`, true),
      )
    }, timeoutMs)
    off = onHostReady(() => {
      clearTimeout(timer)
      off()
      resolve()
    })
  })
}

/**
 * 必须在应用启动最早期调用：Python 会在 bind_api 之后执行
 * window.__tripo.hostReady()，事件也通过 window.__tripo.emit(...) 推入。
 */
export function installHostHooks(): void {
  window.__tripo = {
    hostReady() {
      hostReadyFlag = true
      for (const listener of readyListeners) {
        try {
          listener()
        } catch (err) {
          console.error('[tripo] ready listener failed', err)
        }
      }
      readyListeners.clear()
    },
    emit(name: string, payload: unknown) {
      const bucket = eventListeners.get(name)
      if (!bucket) return
      for (const listener of bucket) {
        try {
          listener(payload)
        } catch (err) {
          console.error('[tripo] event listener failed', name, err)
        }
      }
    },
  }
}

export async function invoke<T = unknown>(
  action: string,
  payload: Record<string, unknown> = {},
  options: InvokeOptions = {},
): Promise<T> {
  let api = window.auroraview?.api
  if (!api || typeof api.invoke !== 'function') {
    // 页面脚本早于 bind_api 存活是常态（刷新后必经），等一会儿而不是直接失败。
    await waitForHostReady()
    api = window.auroraview?.api
  }
  if (!api || typeof api.invoke !== 'function') {
    throw new BridgeError('E_BRIDGE_MISSING', '宿主桥未就绪：auroraview.api.invoke 不存在')
  }
  const res = (await api.invoke({ action, payload })) as Envelope<T> | undefined
  if (!res || typeof res !== 'object') {
    throw new BridgeError('E_BAD_ENVELOPE', '宿主返回了非信封结构')
  }
  if (!res.ok) {
    const err = res.error
    throw new BridgeError(
      err?.code ?? 'E_INTERNAL',
      err?.message ?? '宿主调用失败',
      Boolean(err?.retryable),
      err?.detail ?? {},
    )
  }
  // 慢动作（M1 起）：宿主立即受理并返回 jobId，结果经事件通道回推。
  // 这样 CDP 往返不会卡住 Qt 主线程，Max 界面不冻结。
  if (res.jobId) {
    return await waitForJob<T>(res.jobId, options)
  }
  return res.data as T
}

function waitForJob<T>(jobId: string, options: InvokeOptions = {}): Promise<T> {
  const timeoutMs = options.jobTimeoutMs ?? JOB_TIMEOUT_MS
  return new Promise<T>((resolve, reject) => {
    let settled = false
    const stop = () => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      offResult()
      offError()
      offProgress()
    }
    const timer = setTimeout(() => {
      stop()
      reject(new BridgeError('E_TIMEOUT', `job ${jobId} 超过 ${timeoutMs}ms 未返回`, true))
    }, timeoutMs)
    const offResult = onHostEvent('job.result', (payload) => {
      const msg = payload as { jobId?: string; data?: T }
      if (msg?.jobId !== jobId) return
      stop()
      resolve(msg.data as T)
    })
    const offError = onHostEvent('job.error', (payload) => {
      const msg = payload as { jobId?: string; error?: HostError }
      if (msg?.jobId !== jobId) return
      stop()
      reject(
        new BridgeError(
          msg.error?.code ?? 'E_INTERNAL',
          msg.error?.message ?? '任务失败',
          Boolean(msg.error?.retryable),
          msg.error?.detail ?? {},
        ),
      )
    })
    // 进度是可选消费：没人监听时宿主照发，前端不注册就不产生任何开销。
    const offProgress = options.onProgress
      ? onHostEvent('job.progress', (payload) => {
          const msg = payload as JobProgress
          if (msg?.jobId !== jobId) return
          try {
            options.onProgress?.(msg)
          } catch (err) {
            console.error('[tripo] progress handler failed', err)
          }
        })
      : () => undefined as void
  })
}

/**
 * 握手链的起点：页面 JS 跑起来后回报 /ready，Python 轮询到才 bind_api。
 * 生产环境 readyBase 为空（同源）；开发环境由 Python 通过 ?ready=<assetUrl> 传入。
 * mode:'no-cors' 是为了跨源开发模式也不触发预检，本调用不读取响应。
 */
export function announceReady(): void {
  const params = new URLSearchParams(window.location.search)
  const base = params.get('ready') ?? ''
  const boot = params.get('boot') ?? ''
  const url = `${base}/ready?boot=${encodeURIComponent(boot)}`
  try {
    void fetch(url, { mode: 'no-cors', cache: 'no-store' }).catch(() => undefined)
  } catch {
    // 握手失败会由 Python 侧 8 秒超时兜底，这里不打断渲染
  }
}
