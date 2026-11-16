# R1 工作台 1:1 复刻设计

状态：**设计 + 实现完成，待真机验收（2026-11-15 首版；2026-11-16 按新口径调整）**。
范围：**只复刻 Tripo Studio「3D 工作台」的功能分组与 UI 布局**（用户 2026-11-15 裁定），
不是官网整站，也不是登录页 / 首页 / 活动页。载体是 R1 路线已验收的 auroraview 停靠容器 +
自建 Vue 3 前端，见 [UI-INTEGRATION.md](UI-INTEGRATION.md)。

> **2026-11-16 口径更新（用户裁定）**
> 1. **不再需要中间的 3D 视口**——3D 预览直接用 3ds Max。中央视口整块移除，空间全部给资产库。
> 2. **不再需要「最近任务」**——生成结果以资产库为唯一入口。常驻任务列表与「历史记录」页签删除。
>
> 因此 §3 中的五区是**官网 SSR 证据原貌**，R1 当前实现为四区；§5.1 里中央视口的填充策略已作废，
> 其余填充策略保留。超时 / 结果未知任务的「接回」能力**保留但改为按需出现**（只恢复跟踪，
> 不重新提交，避免第二条付费任务）。

---

## 1. 证据来源（全部来自本地抓取，不靠猜）

| 证据 | 位置 | 用途 |
|---|---|---|
| 工作台 SSR HTML | `.workbuddy/tmp/studio-bundle/index.html` | 五区 DOM 层级、全部可见文案、UnoCSS 类名 |
| 官方样式表 | 同目录 `entry.B8Hu86-b.css` / `default.11VqnMqz.css` / `workspace.C3ahGRNW.css` | 色板、尺寸、圆角、字号、165 个 `i-tripo:*` 图标 mask |
| 解析产物 | `.workbuddy/tmp/studio-dom-tree.txt`、`studio-uno-rules.txt`、`studio-theme-vars.txt` | 逐条可复核的结构 / 规则清单 |
| 真机考察 | [STUDIO-UI-NOTES.md](STUDIO-UI-NOTES.md) §1–§8 | 各叶子面板控件、价格、枚举、DCC 桥接矩阵 |
| 静态源码 | `references/studio-public-code-20261021/` | 路由、任务状态、模型版本、导出参数 |

> 抓取方式见 `.workbuddy/tmp/fetch_studio_css.py`。三个 CSS 是 2026-11-15 新补下的，
> 此前源码考察只拿了 JS chunk——**没有 CSS 就谈不上 1:1**，这是本轮补上的缺口。

---

## 2. 视觉令牌（官网精确值，写进 `web/src/studio/tokens.css`）

| 变量 | 值 | 官网来源 |
|---|---|---|
| 页面底 | `#000` | `--colors-background` |
| 顶栏 / 图标栏 / 右面板 | `#1b1d20` | `--colors-gray-3` |
| 左任务面板 | `#27292c` | `--colors-gray-4` |
| 卡片 / 浮层底 | `#0c0d10`、`#101114`、`#202020` | `--colors-gray-1/2`、SSR 欢迎卡 |
| 主文字 | `#f2f2f2` / `#fafafa` | `--colors-gray-100/50` |
| 次文字 | `#999` / `#666` | `--colors-gray-400/500` |
| 品牌黄（主按钮 / 选中） | `#f9cf00`，hover `#fad933` | `--brand-yellow-01/02` |
| 订阅紫 | `#503be3` | `--brand-purple-01` |
| 半透明层 | `rgba(255,255,255,.05/.1/.2)` | `--colors-white-5/10/20` |
| 圆角 | 胶囊 100px、面板 20px、卡片 12px、控件 8px | `.rounded-25/5/3/2` |
| 字号 | 10 / 12 / 14 / 18px | `.text-2.5/3/3.5/4.5` |
| 视口（官网值，R1 已移除） | `radial-gradient(circle,#575a5d 0,#0e0e10 90%)` | `.viewer-background` |
| 主按钮禁用 | 底 `rgba(255,255,255,.1)`、字 `#666` | `.tripo-button` 变量 |

UnoCSS spacing = 4px，故 `w-13.5=54px`、`w-62=248px`、`size-26.5=106px`、
`h-15=60px`、`h-12=48px`、`h-10=40px`。图标直接使用官网 `--un-icon` mask，文件
`web/src/studio/icons.css`（165 个，原样导出）。

---

## 3. 布局（官网五区证据 → R1 四区实现）

**官网 SSR 原貌（证据，不代表 R1 当前实现）**：

```
┌ 顶栏 60px：LOGO | 3D工作台▼ | 首页 资产 活动 | … 升级 | 发送至 3D 软件 ┐
├ 左图标栏 54px ┬ 左任务面板 248px ┬ 中央视口 flex-1 ┬ 右面板 248px ┤
│ bg-gray-3     │ bg-gray-4       │ 径向渐变       │ bg-gray-3     │
│ 6 域 / 10 项  │ 单一任务面板     │ 空态引导 + 工具栏│ 资产/属性/历史 │
└───────────────┴─────────────────┴───────────────┴───────────────┘
```

**R1 当前实现（2026-11-16 三次口径）**：中央 3D 视口整块删除；资产库不再撑满网页，
改为**左任务面板一半宽的窄侧栏（124px）**，且可像抽屉一样按钮关闭。右侧剩余空间属于
**3ds Max 视口**，插件不渲染、不填内容。区域之间 `padding:0 / gap:0`，零黑色间隔。

```
┌ 顶栏 60px（仅 426px / 关闭时 302px，与下方同宽）：LOGO | 当前模式▾ | 状态徽标 | 状态点 | 资产按钮 | 发送至 3D 软件 ┐
├ 图标栏 54px ┬ 任务面板 248px ┬ 资产库 124px ┬ 3ds Max 视口（宿主，插件不渲染） ┤
│ 6 域 / 10 项│ 单一任务面板   │ 单列缩略图   │ 生成结果的 3D 预览在这里进行      │
│ 零黑缝紧贴  │ 零黑缝紧贴     │ ✕ 可收起     │ 底色 --ws-gray-1，非纯黑        │
└─────────────┴───────────────┴──────────────┴───────────────────────────────────┘
```

- 顶栏：官网原为 `h-12` + `rounded-25` 胶囊 + `bg-gray-3`；R1 收窄到 `--ws-shell-w`，
  `padding:0` / inner 拉满 60px / 圆角归零，整条实心 `bg-gray-3` 与下方无缝（详见 §5.3）。
- 图标栏 `.w-13.5.rounded-l-5.bg-gray-3`：竖排图标（16px）+ 10px 文字，选中项黄色，
  hover 图标 `-rotate-30`，带子项的功能域有 caret 并展开分组。
- 左任务面板 `.w-62.rounded-r-5.bg-gray-4`：标题行（图标 + 12px 文字）→ 双页签（滑块
  `bg-gray-100` + `translateX`）→ 可滚动表单 → 固定在底部的黄主按钮（40px，内联积分）。
- 中央视口 `.viewer-background`：**R1 已移除**（3D 预览交给 3ds Max）；官网原为空态引导 + 活动横幅 + 视图工具栏。
- 资产库窄侧栏 `--ws-desk-w:124px`（= `--ws-task-w / 2`）：标题条压缩为「资产库」+ 常驻 ✕，
  两页签「资产 / 属性」各占一半；资产页改单列 96px 卡片 / 4 张骨架，筛选 chips 换行；
  属性页诊断卡单列 + 边界说明卡。所有压缩只改 CSS，`AssetList.vue` 的 script / template 零改动。
- 抽屉开合：`StudioShell.vue` 的 `rightOpen` 由 `matchMedia('(min-width: 701px)')` 初始化，
  宽屏默认展开、窄停靠默认收起，跨断点自动按新模式重置；关闭时 `translateX(100%)` 滑出 +
  `margin-right: -124px` 回收占位（动画 .28s），顶栏常驻资产按钮可重新展开。
- 零黑缝：`html/body/#app/.ws-root` 底色由 `--ws-bg`(#000) 改 `--ws-gray-1`(#0c0d10)，
  `.ws-body` 的 `padding:12px / gap:1px` 归零，相邻面板圆角归零紧贴拼接；
  顶栏 padding 与胶囊圆角亦归零、inner 拉满 60px（§5.3），顶部不再有黑带 / 黑角。
- 右下角欢迎卡（`border-yellow-1` + `#202020`）：「让3D创作更简单」+ 三条卖点 + 黄色按钮。

**停靠适配**：≥ 701px 资产库为 124px 常驻窄侧栏（可 ✕ 关闭），右侧是宿主视口区域，不因拖宽而变宽；
< 700px 时资产库转为 `position:absolute` 覆盖式抽屉（宽上限 360px，恢复多列卡片），
左任务面板 `flex:1` 吃掉剩余宽度，主按钮仍固定底部；顶栏资产按钮在两种模式下都常驻。

---

## 4. 功能分组（图标栏 6 域 / 10 项，1:1 IA）

| 域 | 子项 | 官网图标 | 面板主按钮（积分） | 接线 |
|---|---|---|---|---|
| 模型 | —（内部双页签 高精度 50 / 智能网格 100） | `generate` | 生成模型 ⓿50 | ✅ `model.*` |
| 智能拆分 ▼ | 智能拆分 / 部件补全 | `segmentation` / `box` | 开始拆分 40 / 无 | 📋 M4 |
| 重拓扑 | — | `remesh` | 重拓扑 10 | 📋 M4 |
| 智能 UV | — | `uv` | 上传 3D 模型 | 📋 M4 |
| 贴图生成 ▼ | 贴图生成 / 编辑 / 贴图放大 / PBR | `texture`/`brush`/`upscaler`/`pbr` | 30 / 5 / — / 5 | 📋 M4 |
| 动画 ▼ | 3D 绑定与动画（含动作库） | `rigging` | 自动绑定 20 | 📋 M4 |

排序按官网「生成 → 网格处理 → UV → 贴图 → 动画」资产加工流水线，不改顺序、不合并面板。

### 模型面板（核心，1:1 控件清单）

1. 双页签：高精度模型（50）/ 智能网格 P2.0（100），价格标在页签上。
2. 输入方式 4 图标横排：`add-image` 单图 / `multi-view` 多视图 / `images` 多图 / `pen` 文本。
   单图上传 JPG·PNG·WEBP ≤20MB；**只有文本输入在当前插件已接线**，其余三项保留 UI 与
   明确提示，不假装能上传。
3. 通用设置 →「几何与贴图」弹出面板（非内嵌）：超清几何精度 / AI补全&3D增强 / 贴图生成 /
   贴图质量 / 去光处理 / PBR / 拓扑 / 面数 500–200 万；标题下注明「我们会自动保存您的设置以便下次使用」。
4. 订阅专享（锁形分组）：分部件生成 New / 8K 贴图 New / 模型私密性（仅分享 / 公开）。
5. AI 模型卡片下拉：`v3.1-20260211` 等，说明「最高质量，预计耗时更久」。
6. 底部主按钮：`bolt` + 生成模型 + 积分徽章；输入未就绪时置灰但价格始终可读。
7. 任务状态区：排队 / 生成中 / 成功 / 失败（含 `banned`/`expired`）、进度、秒表、
   「导出并导入 3ds Max」二次付费确认、失败可接回（常驻最近任务列表已移除，接回改为按需出现）。

### 其余叶子面板（1:1 静态结构，未接线）

| 面板 | 官网结构（逐项复刻） |
|---|---|
| 智能拆分 | 说明语 + 前后示例图 + 「不适用于」两张红叉卡（四边面模型 / 已绑定骨骼模型）+ 主按钮 |
| 部件补全 | 「自动将已拆分的模型补全为干净、封闭的网格」+ 示例图，依赖已拆分模型，空态无主按钮 |
| 重拓扑 | 拓扑 四边/三角 + 智能网格 P1.0 开关 + 面数 500–50000（默认 1 万）+ 主按钮 10 |
| 智能 UV | 约束声明「三角面 ≤80,000 / 四边面 ≤40,000」+ 黄色「上传 3D 模型」按钮 |
| 贴图生成 | 3 输入图标 + 上传区 ≤20MB + 自定义风格（默认「无」）+ 去光处理 New + 2K/4K/8K（8K 锁）+ 30 |
| 编辑 | 生成模式 / 绘制模式 + 提示词 0/1000 + 创意强度滑条 0.6 + 生成贴图预览 5 |
| 贴图放大 / PBR | 为已有贴图模型提升分辨率 / 创建 PBR 材质 + 主按钮 5 |
| 动画 | AI 模型 v2.5（动物）/ v1.0（类人）+ 自动绑定 20 + 动作库搜索框 + 分类 chips + 动作卡片网格 |

> 📋 未接线面板的主按钮**一律禁用**，并在面板底部明示「R1 当前仅接入文生模型与资产导出」。
> 不做假按钮、不谎报任务结果——这是硬规则。

---

## 5. 顶栏与右面板功能接线

| 元素 | 行为 | 接线 |
|---|---|---|
| 3D 工作台 ▼ | 展开当前工作台信息 / 区域 | 本地 |
| 首页 / 资产 / 活动 | 首页 / 资产 → 资产库；活动 → 提示「请在官网查看」 | 本地 |
| 升级 | 官网文案 + 「请在官网账户页升级」提示 | 本地 |
| 发送至 3D 软件 | 右抽屉，DCC 列表 9 项（Blender / **3ds Max v1.0.2** / Unity / Unreal / Maya / Cocos / Godot / ZBrush / SketchUp）+ 连接状态告警条 | 本地，60630 状态只读 |
| 资产页 | 我的资产 / 已收藏 + 5 个筛选 chips + 卡片网格 + 导出并导入 | ✅ `assets.list` / `asset.export` / `asset.import` |
| 属性页 | 后端、区域、Max 版本、握手往返、能力表、诊断 | ✅ `app.capabilities` / `app.ping` |
| ~~历史记录~~ | **已移除**：生成结果统一进资产库；非终态任务接回改为 `Generate.vue` 按需区块，不重复提交 | ✅ `model.jobs` / `model.status`（仅接回用） |
| 登录门 | 未登录时覆盖工作台，登录后放行 | ✅ `auth.*` |

命令契约全部沿用 [UI-INTEGRATION.md](UI-INTEGRATION.md) §7 的白名单 action，
**不新增私有 API 调用、不引入第二套桥、不改 Python 侧**。

---

### 5.1 黑色区域填充策略（2026-11-15 口径，11-16 调整）

用户口径：「黑色区域都可以填充满，不留空」。官网在空场景时视口本来是空的，
R1 **不改视觉令牌**，只在内容层把空处铺满。

> **11-16 二次澄清（重要）**：这里的「填满」指的是**每个区域之间的黑色间隔**（`padding` / `gap` 造成的黑缝），
> **不是**把插件撑满整个网页宽度。因此资产库收窄到 124px 之后，右侧剩余空间是 3ds Max 视口的位置，
> 插件不渲染、不塞占位内容；只要区域之间零黑缝，就算满足「不留空」。

> **11-16 调整**：中央 3D 视口整块删除（含网格 / HUD / 预览舞台 / 快捷坞 / 工具条），
> 空间全部给资产库；下表第一行与「历史空态」行作废，其余三条保留。

| 区域 | 填充内容 | 出处 |
|---|---|---|
| ~~中央视口~~ | **已移除**：3D 预览交给 3ds Max | — |
| 资产库窄栏空态 | 单列 4 张 88px 骨架卡 + 说明区吃掉剩余高度（宽屏多列、窄屏抽屉仍是多列） | `AssetList.vue`（script / template 零改动，仅 CSS） |
| ~~右面板历史空态~~ | **已移除**：历史记录页签删除 | — |
| 左任务面板空余区 | 叶子面板控件较少时，底部流程示意卡（输入 → 功能域 → 资产库 → 3ds Max）用 `flex:1` 吃掉剩余高度 | `TaskPanel.vue`、`tokens.css` |
| 停靠窄屏 | <700px 资产库转覆盖式抽屉，任务面板 `flex:1` 吃掉全部宽度，无黑边 | `tokens.css` 媒体查询 |
| 区域间隔 | `.ws-body` padding/gap 归零、相邻面板圆角归零、底色改 `--ws-gray-1`，图标栏↔任务面板↔资产库零黑缝 | `tokens.css` |
| 窄栏防裁切 | 属性页 `grid-template-columns: minmax(0,1fr)` 单列（原 `minmax(210px,1fr)` 会横向溢出被裁），kv 换行、chips 断词；DCC 抽屉 / 欢迎卡移到资产库右侧不遮挡 | `tokens.css` |

资产库卡片网格改 `repeat(auto-fill, minmax(106px,1fr))`，空态 12 张骨架卡铺满主区高度；
`Generate.vue` 的「最近任务」删除后，说明改为任务面板标题下方的常驻条（不进滚动区，避开 sticky 主按钮）。
未接线的叶子面板仍保持主按钮禁用态；顶栏「活动」改为消息提示，不再往视口写 notice。


### 5.2 资产库窄侧栏与抽屉开合（2026-11-16 三次口径）

| 项 | 值 / 行为 | 出处 |
|---|---|---|
| 宽度 | `--ws-desk-w: 124px` = `--ws-task-w: 248px` 的一半 | `tokens.css` |
| 默认态 | ≥701px 展开 / <701px 收起，由 `matchMedia` 初始化并跨断点重置 | `StudioShell.vue` |
| 关闭入口 | 标题条 ✕ 常驻（不分宽度），`emit('update:open', false)` | `RightPanel.vue` |
| 展开入口 | 顶栏资产按钮常驻，`aria-pressed` 反映状态，选中态黄色 | `StudioShell.vue` / `tokens.css` |
| 动效 | `translateX(100%) + opacity 0 + margin-right:-124px`，.28s 滑出并回收占位 | `tokens.css` |
| 右侧区域 | 3ds Max 视口（宿主），插件只用 `--ws-gray-1` 底色，不填内容 | 用户口径澄清 |
| 区域间隔 | `padding:0 / gap:0`，相邻面板圆角 0，零黑缝 | `tokens.css` |

**验收断言（Playwright）**：`.ws-desk` 宽 124px；`rail.right - task.left == 0` 且
`task.right - desk.left == 0`；点击 ✕ 后 `opacity == 0`，点顶栏资产按钮恢复 `opacity == 1`；
`viewers == 0`、历史记录页签 == 0、常驻「最近任务」== 0。`Generate.vue` / `AssetList.vue`
script 零改动，未新增 action、未提交付费任务。

### 5.3 顶栏与下方内容同宽（2026-11-16 四次口径）

用户口径：「顶部也是，需要缩短，跟下面的宽度一致，且填充间隔的黑边」。
顶栏不再沿用官网全宽胶囊，宽度与下方三块内容严格对齐，且顶栏自身的
`padding` / 圆角 / 上下黑带全部归零。

| 项 | 值 / 行为 | 出处 |
|---|---|---|
| 宽度 | `--ws-shell-w = 54 + 248 (+124)`：展开 **426px**、关闭 **302px**；`.ws-topbar { width: var(--ws-shell-w) }` | `tokens.css` |
| 动态同步 | `.ws-root--desk-open` 绑定 `rightOpen`，✕ 关闭时顶栏同步收 124px，`transition: width .28s` 与抽屉同步 | `StudioShell.vue` / `tokens.css` |
| 黑缝归零 | topbar `padding:0`、inner `height:100%` 拉满 60px、`border-radius:0`、背景移到 topbar 整条 `--ws-gray-3` | `tokens.css` |
| 内容精简 | 426/302px 放不下官网整条导航：隐藏 sep / 首页·资产·活动 / 帮助 / 升级 / 积分 / 长状态文案；保留 LOGO、当前模式按钮、接线状态徽标、状态圆点、资产切换、发送至 3D 软件 | `StudioShell.vue` / `tokens.css` |
| 关闭态 | 302px 下「发送至 3D 软件」只留图标，展开态恢复文字 | `tokens.css` |
| 右侧区域 | 缩短后顶栏右侧与主体右侧同为 `--ws-gray-1`，仍属 3ds Max 视口，不填内容 | 口径延续 §5.2 |
| 连接反馈 | 顶栏新增绿色状态圆点（`title` 为完整连接文案）；删除重复的 `message.success('已连接 Tripo Studio')`——该全屏 toast 按视口居中，收窄后会飘到宿主区或遮住 LOGO。其它通知位置不变 | `StudioShell.vue` / `Panel.vue` |
| 窄停靠 | ≤700px 顶栏 `width:100%`，任务面板 `flex:1`，同样无黑边 | `tokens.css` |

**验收断言（Playwright）**：`topbar.width == desk.right - rail.left == 426`（关闭态
`== task.right == 302`）；`rail.top - topbar.bottom == 0`（无上下黑带）；
`inner.scrollWidth == inner.clientWidth`（内容无横向溢出被裁）；点 ✕ 后顶栏宽度 426 → 302。

### 5.4 筛选项收成一行下拉（2026-11-16 五次口径）

用户口径：「我的资产、已收藏、全部、智能网格、存在贴图、无贴图、已绑定骨骼这些筛选项
可以换一种方式筛选，节约页面空间，优化布局」。124px 窄栏里 2 个归属页签 + 5 个类型 chips
要换行堆 4 行，把空态卡片挤到首屏下方；现在全部收进一个下拉。

| 项 | 值 / 行为 | 出处 |
|---|---|---|
| 常驻占位 | 一行 26px：筛选按钮（当前摘要 + 生效数徽标） + 圆形刷新按钮；原 4 行 chips 归零 | `AssetList.vue` |
| 浮层 | 点击展开，按「归属 / 类型」分组列出全部 7 项，选中项黄色高亮，`max-height:min(320px,60vh)` 可滚 | `AssetList.vue` |
| 交互 | 选项仍调用 `changeOwner` / `changeFilter`（各触发一次 `assets.list`）；选中自动收起；「重置筛选」只发一次请求 | `AssetList.vue` |
| 摘要 | `我的资产 · 全部`，非默认时在按钮上显示生效数量徽标并转黄色 | `AssetList.vue` |
| 业务边界 | `load` / `export` / `resume` / 超时接回一行未动；script 只新增 3 个纯 UI computed + 1 个 `filterOpen` ref + `resetFilters` | `AssetList.vue` |

**验收断言（Playwright）**：`.assets__filterbar` 高 26px；收起时无 `.assets__filter-pop`；
展开后 `.assets__option` 共 7 项；点「智能网格」后摘要变为「我的资产 · 智能网格」且浮层关闭；
「重置筛选」恢复「我的资产 · 全部」。

---

---


## 6. 实现文件

| 文件 | 作用 |
|---|---|
| `web/src/studio/tokens.css` | 视觉令牌 + 四区布局 / 组件样式 |
| `web/src/studio/icons.css` | 官网 165 个图标 mask（原样导出） |
| `web/src/studio/catalog.ts` | IA 数据、文案、价格、面板控件配置、接线状态 |
| `web/src/studio/StudioShell.vue` | 四区外壳 + 顶栏 + 资产库开合状态（matchMedia 同步）+ 登录门 + 欢迎卡 |
| `web/src/studio/RailNav.vue` | 左图标栏（6 域 / 10 项，展开 / 选中） |
| `web/src/studio/TaskPanel.vue` | 左任务面板分发（模型 → Generate.vue，其余 → GenericPanel.vue） |
| `web/src/studio/GenericPanel.vue` | 11 个叶子面板的 1:1 配置驱动渲染 |
| `web/src/studio/RightPanel.vue` | 124px 资产库窄侧栏（可关闭抽屉）/ 属性（历史记录已移除） |
| ~~`web/src/studio/ViewerStage.vue`~~ | **已删除**（11-16 中央 3D 视口移除） |
| `web/src/studio/DccDrawer.vue` | 发送至 3D 软件抽屉 |
| `web/src/Panel.vue` | 改为外壳；保留握手、登录态、能力表、事件订阅 |
| `web/src/Generate.vue` / `AssetList.vue` | **script 逻辑零改动**，模板与样式改为官网深色 1:1 |
| `web/src/App.vue` / `theme.ts` / `style.css` | Naive UI 深色主题 + 页面底色 |

---

## 7. 验收清单

**静态（本轮已跑）**：typecheck、vite build、`scripts/preflight_web_m0.py`、pytest 全量。
逐项核对：色板 12 项、四区尺寸 4 项、图标栏 6 域 / 10 项、模型面板 7 组控件、
叶子面板 11 个、顶栏 4 组、资产库 2 页签、DCC 9 项；另核对「无 `.ws-viewer` / 无历史记录页签 /
无常驻最近任务列表」与「700–900px 不留黑边」。

**真机（待用户）**：重启 Max → 打开面板 → 确认深色四区渲染 → 切换 6 域 →
模型域文本生成 → 资产库导出导入 → 顶栏 DCC 抽屉 → 拖宽 dock 看资产库自动常驻。
⚠️ 生成 / 导出为付费动作，须由用户手动确认。

---

## 8. 明确不做

- 不嵌官网页面、不加载官网 JS、不调私有 API（沿用既有裁定）。
- 不做中央 3D 视口 / Three.js 预览——3D 预览交给 3ds Max（2026-11-16 用户裁定）。
- 不做常驻「最近任务 / 历史记录」列表——生成结果以资产库为唯一入口；仅保留超时任务按需接回。
- 不实现官网登录 / 注册 / 首页 / 活动页；插件登录走自有 `auth.*` 门。
- 未接线的 11 个叶子面板只做 UI 与状态，不产生任何云端任务。


### 5.5 3D 工作台四模式切换（2026-11-16 六次口径）

用户口径：「3D 工作台切换的下拉框里的切换内容改为：国内 Studio、国外 Studio、
国内 API、国外 API 四种模式切换，然后分析这些模式能不能使用一种 UI，哪些需要重新设计，
增加还是减少」。完整分析见 [R1-MODES.md](R1-MODES.md)。

| 项 | 值 / 行为 | 出处 |
|---|---|---|
| 下拉内容 | **顶栏按钮直显当前模式**（国内 Studio / 国外 Studio / 国内 API / 国外 API，19:30 口径）；点开按「Studio 会话 / 开放 API」分组列出 4 项，每项显示端点 + 鉴权 + 接线标签（已接线 / 部分接线 / **旧插件已跑通**） | `StudioShell.vue` / `modes.ts` |
| 模式矩阵 | `区域(cn/ov) × 通道(Studio/API)`；`cn-studio` 为默认且唯一端到端接线 | `modes.ts` |
| 切换反馈 | 顶栏按钮随模式改名、紧凑状态徽标（已接线 / 部分 / 旧插件，黄 / 灰 / 绿三态）、下拉选中态、属性页 6 张模式诊断卡与「需增 / 需减」摘要 | `StudioShell.vue` / `RightPanel.vue` |
| 持久化 | `localStorage['tripo.ws.mode.v1']`；隐私模式静默退回默认 | `modes.ts` / `Panel.vue` |
| 关闭方式 | 点选 / 点外部 / Esc；无全屏 toast（沿用 §5.3 口径） | `StudioShell.vue` |
| 浮层定位 | 挂在 `.ws-topbar` 直接子级（`top:100%`），避开 `.ws-topbar__inner` 的 `overflow:hidden`；≥701px 保留模式按钮 caret | `tokens.css` |
| 接线边界 | **切换只改界面声明**：命令契约无 `mode.*` action，`CommandRouter(region=...)` 由宿主启动时构造；不调用 `invoke`、不产生云端任务。**19:18 修正**：API 两格的数据层由旧插件 0.6.2 实现并真机跑通（用户口述），不是「从零设计」，详见 `R1-MODES.md §1.1` | `PROJECT.json:workspaceModes`、`ui/panel.py`、`providers.py`/`processing.py` |

**UI 复用结论**：四区骨架 / 视觉令牌 / 6 域 IA / 业务组件全部共用（14 个 UI 单元里
8 个零改动、4 个小改、1 个整块替换＝登录门、1 个新增＝模式表）；只有登录门、
能力禁用态、计费文案需要按模式差异化。旧插件用 `QStackedWidget` 换两套工作区，R1 压成一套外壳。
**19:18 修正**：API 模式数据层零新增（复用旧插件 v2/v3 客户端），UI **净减少**：增 3 类状态件 /
减 6 项（会话登录链 + 3 个 Studio 专属工具）；展 UV 在 API 模式有 `/mesh/uv`，不算缺口。
`Generate.vue` / `AssetList.vue`
script 与 template 零改动，未新增 action、未改 Python、未提交付费任务。

**验收断言（Playwright）**：`.ws-mode__option == 4`、分组 == 2、浮层不越视口；
按钮文本 `国内 Studio → 国外 API → 国内 Studio` 且不含「3D 工作台」；
点「国外 API」后徽标 `旧插件`、存储 `ov-api`、浮层关闭；属性页
`data-state="legacy"` 存在且 `scrollWidth == clientWidth`；点回「国内 Studio」恢复基线。

### 5.6 顶栏按钮直显当前模式（2026-11-16 七次口径，19:30）

用户口径：「不再显示『3D 工作台』而是显示 4 种模式中的当前模式」。

| 项 | 变更 |
|---|---|
| 按钮 | 固定文案「3D 工作台」→ `{{ currentMode.label }}`，随 `props.mode` 响应式变化；保留 caret、`ws-navbtn--active` 黄色高亮与 `aria-label` |
| 徽标 | 原显示模式简称「国内·Studio」，与按钮重复 → 改显示 `statusShort`（已接线 / 部分 / 旧插件 / 计划）；完整状态仍在 `title`、下拉标签与属性页诊断卡 |
| 浮层抬头 | 右侧「区域 × 通道」→「当前：xxx」，与按钮同步 |
| 宽度 | 按钮约 +14px、徽标约 -21px，净减少约 7px，426px 展开态不溢出；302px 关闭态隐藏徽标（与发送按钮文字同规则）；≤700px 徽标本就隐藏 |
| 边界 | 模板 / 样式 + `modes.ts` 元数据字段；`Panel.vue` 握手、登录态、能力表与模式持久化零改动，未新增 action、未改 Python、未提交付费任务 |
