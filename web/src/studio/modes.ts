/**
 * R1 工作台四模式元数据：区域(cn/ov) × 通道(Studio 会话 / 开放 API)。
 *
 * 这是「界面模式声明」，不是数据层开关：Python 侧 CommandRouter 的 region 在启动时
 * 由 panel_web.py 构造，当前命令契约（UI-INTEGRATION.md §7）没有切换 action。
 * 因此本文件只驱动 UI 的条件渲染与诊断展示，绝不发起 invoke，也不改付费链路。
 *
 * 证据出处（每条都可追溯）：
 *  - src/tripo_max_ai/login_regions.py        HOSTS / CN_CAPABILITIES / OV_CAPABILITIES
 *  - src/tripo_max_ai/account.py              REGIONS（v2 / v3 base URL）
 *  - src/tripo_max_ai/ui/web/commands.py      _app_capabilities.features.regions = ["cn"]
 *  - contracts/studio-channel.json            international.enabledActions / blockedActions
 *  - docs/API-V3-COVERAGE.md                  v3 端点对照与四个功能缺口
 *  - docs/BRANCH-ROUTES.md §6                R4(API) 出局 / R5(Studio) 唯一数据层
 */

export type WorkbenchRegion = 'cn' | 'ov'
export type WorkbenchChannel = 'studio' | 'api'
export type WorkbenchModeKey = 'cn-studio' | 'ov-studio' | 'cn-api' | 'ov-api'
/** wired=端到端接线；partial=只读证据级；planned=仅设计，未接线。 */
export type ModeReadiness = 'wired' | 'partial' | 'planned'

export interface WorkbenchMode {
  key: WorkbenchModeKey
  label: string
  short: string
  region: WorkbenchRegion
  channel: WorkbenchChannel
  host: string
  auth: string
  readiness: ModeReadiness
  readinessLabel: string
  note: string
  evidence: string[]
  /** 相对当前工作台需要「增加」的 UI 件。 */
  add: string[]
  /** 相对当前工作台需要「减少 / 禁用」的 UI 件。 */
  remove: string[]
}

/** 四种 API 模式共同缺失的 Studio 专属精修工具（API-V3-COVERAGE.md §3）。 */
export const API_ONLY_GAPS = ['智能 UV', '局部重绘', '贴图放大', '独立 PBR'] as const

const API_ADD = [
  'API Key 输入 + DPAPI 保存 / 余额只读探针',
  'credit 计费确认（1 credit ≈ ¥0.07，与网页会员额度互不互通）',
  '/v3/files 上传入口 + task_id 轮询适配（现 jobId 语义来自 Studio）',
  '四个 Studio 专属工具的「无对应端点」说明',
]

export const WORKSPACE_MODES: WorkbenchMode[] = [
  {
    key: 'cn-studio',
    label: '国内 Studio',
    short: '国内·Studio',
    region: 'cn',
    channel: 'studio',
    host: 'studio.tripo3d.com',
    auth: '手机号 + 短信验证码（5 分钟）',
    readiness: 'wired',
    readinessLabel: '已接线',
    note: '当前唯一端到端接线的数据层（R5 无头 Studio 会话）。官方 DCC Bridge 仅国内可用。',
    evidence: ['login_regions.py:HOSTS/CN_CAPABILITIES', 'commands.py:features.regions=["cn"]', 'BRANCH-ROUTES.md §6'],
    add: [],
    remove: [],
  },
  {
    key: 'ov-studio',
    label: '国外 Studio',
    short: '国外·Studio',
    region: 'ov',
    channel: 'studio',
    host: 'studio.tripo3d.ai',
    auth: '邮箱 + 密码 / 验证码；OAuth 仅人工窗口',
    readiness: 'partial',
    readinessLabel: '部分接线',
    note: '只读探针与 assets.list 静态证据；text.* / asset.* 在契约里被标为 blocked，需插件代理内核，真机未验。',
    evidence: ['contracts/studio-channel.json:international', 'login_regions.py:OV_CAPABILITIES', 'docs/STUDIO-INTL.md'],
    add: ['邮箱 / 密码登录分支', '代理内核状态与人工窗口引导', '国际站端点与会话区域提示'],
    remove: ['手机号验证码自动登录', 'OAuth 自动代填', '未验证的付费动作（text.* / asset.*）'],
  },
  {
    key: 'cn-api',
    label: '国内 API',
    short: '国内·API',
    region: 'cn',
    channel: 'api',
    host: 'openapi.tripo3d.com/v3',
    auth: 'API Key（DPAPI 加密保存）',
    readiness: 'planned',
    readinessLabel: '未接线',
    note: 'R4 曾裁定出局；v2 端点 2026-11-01 起停用，国内 v3 base 需在控制台确认，尚无真实调用证据。',
    evidence: ['account.py:REGIONS', 'API-V3-COVERAGE.md §1/§4', 'BRANCH-ROUTES.md §6'],
    add: [...API_ADD],
    remove: ['Studio 会话登录门（5 个 stage）', '验证码 / OAuth 相关控件', '会话态 DCC Bridge 提示', ...API_ONLY_GAPS],
  },
  {
    key: 'ov-api',
    label: '国外 API',
    short: '国外·API',
    region: 'ov',
    channel: 'api',
    host: 'openapi.tripo3d.ai/v3',
    auth: 'API Key（DPAPI 加密保存）',
    readiness: 'planned',
    readinessLabel: '未接线',
    note: 'v3 端点对照已完成（文档级），未发起任何真实 API 调用；R4 出局后未投入实施。',
    evidence: ['account.py:REGIONS', 'API-V3-COVERAGE.md §2/§3', 'processing.py:BASE'],
    add: [...API_ADD],
    remove: ['Studio 会话登录门（5 个 stage）', '验证码 / OAuth 相关控件', '会话态 DCC Bridge 提示', ...API_ONLY_GAPS],
  },
]

export const MODE_GROUPS: Array<{ label: string; keys: WorkbenchModeKey[] }> = [
  { label: 'Studio 会话（网页数据层）', keys: ['cn-studio', 'ov-studio'] },
  { label: '开放 API（REST 数据层）', keys: ['cn-api', 'ov-api'] },
]

export const DEFAULT_MODE: WorkbenchModeKey = 'cn-studio'
export const MODE_STORAGE_KEY = 'tripo.ws.mode.v1'

export function getMode(key: WorkbenchModeKey): WorkbenchMode {
  return WORKSPACE_MODES.find((item) => item.key === key) ?? WORKSPACE_MODES[0]
}

/** 本地只记 UI 偏好；真正的区域/通道以宿主 capabilities 为准。 */
export function loadMode(): WorkbenchModeKey {
  try {
    const stored = localStorage.getItem(MODE_STORAGE_KEY)
    if (stored && WORKSPACE_MODES.some((item) => item.key === stored)) {
      return stored as WorkbenchModeKey
    }
  } catch {
    // 隐私模式下 localStorage 可能不可用，退回默认模式即可。
  }
  return DEFAULT_MODE
}

export function saveMode(key: WorkbenchModeKey): void {
  try {
    localStorage.setItem(MODE_STORAGE_KEY, key)
  } catch {
    // 同上：写不进去只影响下次打开时的默认值，不影响本次会话。
  }
}
