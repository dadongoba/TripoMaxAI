/**
 * 宿主桥：唯一与 Python 通信的出口。
 * 约定见 docs/UI-INTEGRATION.md 第 7 节：
 *   invoke({ action, payload }) -> { ok, data | error, jobId? }
 */

export interface HostError {
  code: string
  message: string
  retryable?: boolean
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

  constructor(code: string, message: string, retryable = false) {
    super(message)
    this.name = 'BridgeError'
    this.code = code
    this.retryable = retryable
  }
}

type EventListener = (payload: unknown) => void
type ReadyListener = () => void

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
): Promise<T> {
  const api = window.auroraview?.api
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
    )
  }
  return res.data as T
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
