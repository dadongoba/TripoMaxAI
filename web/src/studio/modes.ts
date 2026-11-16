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
 *
 * 19:18 修正（用户口述：旧插件已跑通 API 模式）：R4 出局是「新插件自建 UI 路线」的
 * 决策，不等于 API 数据层不存在。旧插件 0.6.2 的 Qt 面板本来就有 Studio/API 双模式
 * （PROJECT.json:workspaceModes，默认 api，QSettings 持久化），区域 Key、v2/v3 客户端、
 * 任务状态机与区域绑定护栏均已实现并真机跑通。故 API 两格改判为 legacy。
 */

export type WorkbenchRegion = 'cn' | 'ov'
export type WorkbenchChannel = 'studio' | 'api'
export type WorkbenchModeKey = 'cn-studio' | 'ov-studio' | 'cn-api' | 'ov-api'
/** wired=R1 已接线；partial=只读证据级；legacy=旧插件已跑通、R1 未接线；planned=仅设计。 */
export type ModeReadiness = 'wired' | 'partial' | 'legacy' | 'planned'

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
  /** 顶栏紧凑状态徽标（426px 顶栏用，完整文案仍在 readinessLabel / title）。 */
  statusShort: string
  note: string
  evidence: string[]
  /** 相对当前工作台需要「增加」的 UI 件。 */
  add: string[]
  /** 相对当前工作台需要「减少 / 禁用」的 UI 件。 */
  remove: string[]
}

/** 仅 Studio 有的 3 个工具（PROJECT.json:studioOnlyTools；STUDIO-WORKSPACE.md §16-18）。
 *  修正：展 UV 不算缺口（processing.py ROUTES 含 /mesh/uv）；局部重绘在 API 模式有
 *  「按部件限定」等价路径，缺的只是像素级画笔。 */
export const STUDIO_ONLY_TOOLS = ['像素级画笔重绘', '纯纹理放大', '独立 PBR 工具'] as const

// 数据层零新增：旧插件已有 Key/区域、余额、/files 上传、task_id 轮询、区域绑定。
// R1 只需把它们的「状态可见性」搬进这套 UI。
const API_ADD = [
  '「区域 + API Key」账号卡（沿用旧插件 ui/account.py 字段语义）',
  '只读任务 ID / 状态显示（沿用旧插件任务状态机）',
  'credit 计费文案（与网页会员额度互不互通）',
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
    statusShort: '已接线',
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
    statusShort: '部分',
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
    host: 'openapi.tripo3d.com/v3 (+ v2 创建链)',
    auth: '区域 API Key · DPAPI 每区域独立',
    readiness: 'legacy',
    readinessLabel: '旧插件已跑通',
    statusShort: '旧插件',
    note: '旧插件 0.6.2 的 API 模式已真机跑通（用户 19:18 确认）：cn Key + v2 创建链 / v3 后处理；R1 web 面板尚未接这份数据层。',
    evidence: ['PROJECT.json:workspaceModes', 'ui/panel.py:QTabBar+QStackedWidget', 'ui/account.py:AccountDialog', 'providers.py/processing.py/generation_v3.py', 'generation_tasks.py', 'ACCOUNT-SETTINGS.md'],
    add: [...API_ADD],
    remove: ['Studio 会话登录门（5 个 stage）', '验证码 / OAuth 控件', '会话态 DCC 提示', ...STUDIO_ONLY_TOOLS],
  },
  {
    key: 'ov-api',
    label: '国外 API',
    short: '国外·API',
    region: 'ov',
    channel: 'api',
    host: 'openapi.tripo3d.ai/v3 (+ v2 创建链)',
    auth: '区域 API Key · DPAPI 每区域独立',
    readiness: 'legacy',
    readinessLabel: '旧插件已跑通',
    statusShort: '旧插件',
    note: '旧插件默认区域即 ov，API 模式已真机跑通（用户 19:18 确认）：v2/v3 双版本客户端 + 12 个功能页；R1 web 面板尚未接线。',
    evidence: ['PROJECT.json:workspaceModes(default=api)', 'account.py:REGIONS(ov)', 'ui/panel.py:12 API 功能页', 'processing.py:BASE/ROUTES', 'STUDIO-WORKSPACE.md'],
    add: [...API_ADD],
    remove: ['Studio 会话登录门（5 个 stage）', '验证码 / OAuth 控件', '会话态 DCC 提示', ...STUDIO_ONLY_TOOLS],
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
