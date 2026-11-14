/** 与 Python commands.py 的 app.capabilities 信封对齐。 */
export interface Capabilities {
  version: string
  backend: string
  region: string
  maxVersion: string | null
  actions: string[]
  mutating: string[]
  events: string[]
  features: Record<string, unknown>
}

export type RightTab = 'assets' | 'properties' | 'history'
