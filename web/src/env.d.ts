/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<Record<string, unknown>, Record<string, unknown>, unknown>
  export default component
}

interface Window {
  /** auroraview 注入的宿主桥；页面加载后由 bind_api 补齐 api.* */
  auroraview?: {
    api?: Record<string, (payload?: unknown) => Promise<unknown>>
  }
  /** 本前端向 Python 暴露的接收端（emit / hostReady） */
  __tripo?: {
    emit: (name: string, payload: unknown) => void
    hostReady: () => void
  }
}
