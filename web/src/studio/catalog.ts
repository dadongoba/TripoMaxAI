/**
 * 工作台 1:1 复刻的 IA / 文案 / 控件配置。
 * 每条数据都来自官网 SSR DOM、Nuxt CSS 与 docs/STUDIO-UI-NOTES.md，
 * 不在组件里散落硬编码文案。详见 docs/R1-UI-REPLICA.md §3–§5。
 */

export interface RailEntry {
  key: string
  label: string
  icon: string
  wired?: boolean
}

export interface RailGroup {
  key: string
  label: string
  icon: string
  caret?: boolean
  wired?: boolean
  children?: RailEntry[]
}

/** 图标栏：6 个功能域，顺序与官网一致（生成 → 网格 → UV → 贴图 → 动画）。 */
export const RAIL_GROUPS: RailGroup[] = [
  { key: 'model', label: '模型', icon: 'generate', wired: true },
  {
    key: 'segmentation', label: '智能拆分', icon: 'segmentation', caret: true,
    children: [
      { key: 'segmentation', label: '智能拆分', icon: 'segmentation' },
      { key: 'completion', label: '部件补全', icon: 'box' },
    ],
  },
  { key: 'retopology', label: '重拓扑', icon: 'remesh' },
  { key: 'smart-uv', label: '智能 UV', icon: 'uv' },
  {
    key: 'texture', label: '贴图生成', icon: 'texture', caret: true,
    children: [
      { key: 'texture', label: '贴图生成', icon: 'texture' },
      { key: 'texture-edit', label: '编辑', icon: 'brush' },
      { key: 'upscaler', label: '贴图放大', icon: 'upscaler' },
      { key: 'pbr', label: 'PBR', icon: 'pbr' },
    ],
  },
  { key: 'rigging', label: '动画', icon: 'rigging', caret: true },
]

export type Control =
  | { kind: 'text'; text: string }
  | { kind: 'notice'; text: string; tone?: 'warn' | 'info' }
  | { kind: 'examples'; items: Array<{ label: string; bad?: boolean; icon?: string }> }
  | { kind: 'segmented'; label: string; options: string[]; initial?: number }
  | { kind: 'switch'; label: string; badge?: string; initial?: boolean }
  | { kind: 'slider'; label: string; min: number; max: number; step: number; initial: number; unit?: string }
  | { kind: 'resolution'; label: string; options: string[]; locked?: string[] }
  | { kind: 'upload'; title: string; hint: string }
  | { kind: 'select'; label: string; options: Array<{ value: string; label: string }> }
  | { kind: 'chips'; label: string; options: string[] }
  | { kind: 'prompt'; label: string; max: number; placeholder?: string }
  | { kind: 'library'; searchPlaceholder: string; chips: string[]; cards: string[] }

export interface PanelSpec {
  key: string
  title: string
  icon: string
  credits?: number
  actionLabel?: string
  wired?: boolean
  controls: Control[]
  footerNote?: string
}

export const MODEL_TABS = [
  { label: '高精度模型', credits: 50, hint: 'v3.1 · 最高质量' },
  { label: '智能网格 P2.0', credits: 100, hint: 'Nexus · 四边面可编辑' },
]

export const MODEL_INPUTS = [
  { key: 'single', label: '单图上传', icon: 'add-image' },
  { key: 'multiview', label: '多视图', icon: 'multi-view' },
  { key: 'multi', label: '多图', icon: 'images' },
  { key: 'text', label: '文本', icon: 'pen' },
]

export const MODEL_VERSIONS = [
  { value: 'v3.1-20260211', label: 'v3.1-20260211 · 最高质量，预计耗时更久' },
  { value: 'v3.0-20250812', label: 'v3.0-20250812' },
  { value: 'P2-20260801', label: 'P2.0-20260801 · 四边面可编辑' },
  { value: 'P1-20260311', label: 'P1.0-20260311' },
  { value: 'v2.5-20250123', label: 'v2.5-20250123 · 适合动物' },
]

/** 11 个叶子面板：官网结构逐项复刻，主按钮禁用且不产生云端任务。 */
export const PANELS: PanelSpec[] = [
  {
    key: 'segmentation', title: '智能拆分', icon: 'segmentation', credits: 40, actionLabel: '开始拆分',
    controls: [
      { kind: 'text', text: '将模型拆分为可编辑部件' },
      { kind: 'examples', items: [
        { label: '整体模型 → 可编辑部件', icon: 'cube' },
        { label: '四边面模型', bad: true, icon: 'quad' },
        { label: '已绑定骨骼的模型', bad: true, icon: 'rigging' },
      ] },
      { kind: 'notice', text: '不适用于：四边面模型、已绑定骨骼的模型', tone: 'warn' },
    ],
  },
  {
    key: 'completion', title: '部件补全', icon: 'box',
    controls: [
      { kind: 'text', text: '自动将已拆分的模型补全为干净、封闭的网格' },
      { kind: 'examples', items: [
        { label: '拆分后的部件', icon: 'puzzle' },
        { label: '补全后的封闭网格', icon: 'geometry' },
      ] },
      { kind: 'notice', text: '需要先完成智能拆分：当前没有可补全的部件。' },
    ],
    footerNote: '空态无主按钮——与官网一致，依赖已拆分模型。',
  },
  {
    key: 'retopology', title: '重拓扑', icon: 'remesh', credits: 10, actionLabel: '开始重拓扑',
    controls: [
      { kind: 'segmented', label: '拓扑', options: ['四边面', '三角面'] },
      { kind: 'switch', label: '智能网格 P1.0', initial: false },
      { kind: 'slider', label: '面数控制', min: 500, max: 50000, step: 500, initial: 10000, unit: '面' },
    ],
  },
  {
    key: 'smart-uv', title: '智能 UV', icon: 'uv', actionLabel: '上传 3D 模型',
    controls: [
      { kind: 'notice', text: '三角面 ≤ 80,000 / 四边面 ≤ 40,000', tone: 'warn' },
      { kind: 'text', text: '上传 3D 模型，自动展开可编辑 UV。' },
      { kind: 'upload', title: '上传 3D 模型', hint: 'OBJ、FBX、STL、GLB\n大小 ≤150MB' },
    ],
    footerNote: '官网该按钮为黄色主按钮（外部模型走 import_user_model 入口）。',
  },
  {
    key: 'texture', title: '贴图生成', icon: 'texture', credits: 30, actionLabel: '生成贴图',
    controls: [
      { kind: 'chips', label: '输入方式', options: ['贴图', '几何', '笔刷'] },
      { kind: 'upload', title: '上传', hint: 'JPG,PNG,WEBP\n图片大小 ≤ 20MB' },
      { kind: 'select', label: '自定义你的贴图风格', options: [
        { value: 'none', label: '无' }, { value: 'realistic', label: '写实' }, { value: 'stylized', label: '风格化' },
      ] },
      { kind: 'switch', label: '去光处理', badge: 'New' },
      { kind: 'resolution', label: '贴图分辨率', options: ['2K', '4K', '8K'], locked: ['8K'] },
    ],
  },
  {
    key: 'texture-edit', title: '编辑（局部重绘）', icon: 'brush', credits: 5, actionLabel: '生成贴图预览',
    controls: [
      { kind: 'segmented', label: '模式', options: ['生成模式', '绘制模式'] },
      { kind: 'prompt', label: '提示词', max: 1000, placeholder: '描述想要重绘的内容…' },
      { kind: 'slider', label: '创意强度', min: 0, max: 1, step: 0.05, initial: 0.6 },
    ],
  },
  {
    key: 'upscaler', title: '贴图放大', icon: 'upscaler',
    controls: [
      { kind: 'text', text: '为已有贴图模型提升分辨率，保留细节与 PBR 通道。' },
      { kind: 'examples', items: [{ label: '低分辨率贴图 → 高清贴图', icon: 'images' }] },
    ],
  },
  {
    key: 'pbr', title: 'PBR 生成', icon: 'pbr', credits: 5, actionLabel: '生成PBR',
    controls: [
      { kind: 'text', text: '为已有贴图模型创建 PBR 材质（法线 / 粗糙度 / 金属度）。' },
      { kind: 'examples', items: [{ label: '贴图模型 → PBR 材质', icon: 'pbr' }] },
    ],
  },
  {
    key: 'rigging', title: '动画', icon: 'rigging', credits: 20, actionLabel: '自动绑定',
    controls: [
      { kind: 'select', label: 'AI 模型', options: [
        { value: 'v2.5', label: 'v2.5 · 适用于动物' },
        { value: 'v1.0', label: 'v1.0 · 适用于类人角色' },
      ] },
      { kind: 'library', searchPlaceholder: '搜索动作', chips: ['全部', '基础', '情感', '互动', '专业场景', '特定场景'],
        cards: ['行走', '奔跑', '跳跃', '挥手', '坐下', '待机', '攻击', '舞蹈', '打招呼'] },
    ],
  },
]

export const PANEL_MAP: Record<string, PanelSpec> = Object.fromEntries(PANELS.map((p) => [p.key, p]))

export interface DccEntry {
  name: string
  key: string
  port: number | null
  format: string
  preset: string
  packaging: string
  version: string
}

/** 官网「发送至 3D 软件」抽屉完整矩阵（STUDIO-UI-NOTES.md §8.3）。 */
export const DCC_LIST: DccEntry[] = [
  { name: 'Blender', key: 'blender', port: 60600, format: 'FBX', preset: 'blender', packaging: 'embedded', version: 'v1.1.0' },
  { name: '3ds Max', key: '3ds_max', port: 60630, format: 'FBX', preset: '3dsMax', packaging: 'embedded', version: 'v1.0.2' },
  { name: 'Unity', key: 'unity', port: 60610, format: 'FBX', preset: 'blender', packaging: 'zip', version: 'v1.0.1' },
  { name: 'Unreal', key: 'unreal', port: 60620, format: 'FBX', preset: 'blender', packaging: 'zip', version: 'v1.0.4' },
  { name: 'Maya', key: 'maya', port: 60640, format: 'FBX', preset: '3dsMax', packaging: 'embedded', version: 'v1.0.2' },
  { name: 'Cocos', key: 'cocos', port: 60660, format: 'FBX', preset: 'blender', packaging: 'zip', version: 'v1.0.0' },
  { name: 'Godot', key: 'godot', port: 60650, format: 'FBX', preset: 'blender', packaging: 'zip', version: 'v1.0.0' },
  { name: 'ZBrush', key: 'zbrush', port: 60670, format: 'OBJ', preset: 'blender', packaging: '—', version: 'mac/win' },
  { name: 'SketchUp', key: 'sketchup', port: 60700, format: 'GLB', preset: 'blender', packaging: 'embedded', version: 'v1.0.0' },
]

export const TOP_NAV = ['首页', '资产', '活动']
export const VIEWER_TOOLS = ['camera', 'rotation', 'scale', 'full-screen', 'grid', 'save']
export const ONBOARD_ITEMS = [
  { icon: 'pen', label: '文字/图片快速生成3D模型' },
  { icon: 'brush', label: '一键贴图&智能局部重绘' },
  { icon: 'gift', label: '每月免费积分' },
]
