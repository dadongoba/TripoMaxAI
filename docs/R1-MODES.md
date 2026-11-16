# R1 工作台四模式：UI 复用性分析

状态：**设计分析 + 界面切换器实现（2026-11-16）**。
**19:18 修正**：用户指出「API 模式可以看看旧插件怎么做的；旧插件已跑通了」。本版按旧插件 0.6.2 的代码与文档重新判定 API 两格，并更正上一版两处错误结论（API 无展 UV、四个功能缺口）。

用户口径：「3D 工作台切换的下拉框内容改为国内 Studio / 国外 Studio / 国内 API / 国外 API 四种模式，并分析这些模式能不能使用一种 UI，哪些需要重新设计，增加还是减少」。

边界说明：仓库里多处 `runtimeValidated: false` 是当时**离线静态证据**的标记，不代表当前真机状态；用户 19:18 口述旧插件 API 模式已跑通，本版以此为准。**本轮没有发起任何真实 API 调用、没有提交付费任务、没有重启 Max 复核。**

---

## 0. 结论先行

| 问题 | 结论 |
|---|---|
| 能不能用一种 UI | **能，而且这是项目早有的设计意图**：`docs/STUDIO-CHANNEL.md:20` 2026-10-21 就写了「API 模式继续使用现有官方接口……**界面可以共用**」。但旧插件实现用的是 `QStackedWidget` 换两套整页工作区；R1 把它压成**一套四区外壳 + 能力矩阵** |
| 哪些必须重新设计 | **只有 3 处 UI 小件**：① 登录门（整块换）② 能力/禁用态映射 ③ 状态与计费文案。**API 数据层一行都不用重写**——旧插件 `providers.py` / `processing.py` / `generation_v3.py` / `*tasks.py` 已实现并跑通 |
| 增加还是减少 | **UI 净减少、数据层零新增**。相对「国内 Studio」基线：国外 Studio 增 3 减 3；两种 API 模式各 **增 3 类状态件 / 减 6 项**（3 类会话控件 + 3 个 Studio 专属工具），上传、轮询、Key 存储、区域绑定全部复用 |
| 现在能不能真切换 | R1 web 面板仍只做界面声明；但 API 模式不再是「从零接线」，只需把旧插件客户端适配成 `commands.py` 的白名单 action |

> 关键澄清：**R4「出局」是 2026-11-14 针对「新插件自建 UI 路线」的决策**（`BRANCH-ROUTES.md §6`），不是「API 数据层不存在」。旧插件 0.6.2 的 API 模式一直存在并已跑通，两条路线不矛盾。

---

## 1. 四模式 = 区域 × 通道 的 2×2 矩阵

| 模式 | 区域码 | 通道 | 端点 | 鉴权 | 状态 | 证据 |
|---|---|---|---|---|---|---|
| 国内 Studio | `cn` | Studio 会话 | `studio.tripo3d.com` | 手机号 + 短信验证码（TTL 300s） | **已接线**：R1 的 R5 CDP 会话 + 旧插件 Studio 会话默认 `cn` | `login_regions.py:HOSTS`；`ui/panel.py:164`；`commands.py:features.regions` |
| 国外 Studio | `ov` | Studio 会话 | `studio.tripo3d.ai` | 邮箱 + 密码/验证码；OAuth 仅人工窗口 | **部分接线**：只读探针 + `assets.list` 静态证据；契约里 `text.*` / `asset.*` 为 blocked；旧插件会话硬编码 `cn`，无跑通证据 | `contracts/studio-channel.json:international`；`login_regions.py:OV_CAPABILITIES` |
| 国内 API | `cn` | 开放 API | `api.tripo3d.com/v2/openapi` + `openapi.tripo3d.com/v3` | 区域 API Key，DPAPI 每区域独立 | **旧插件已跑通**（R1 web 面板未接线） | `PROJECT.json:workspaceModes`；`ui/account.py`；`providers.py`/`processing.py` |
| 国外 API | `ov` | 开放 API | `api.tripo3d.ai/v2/openapi` + `openapi.tripo3d.ai/v3` | 区域 API Key，DPAPI 每区域独立 | **旧插件已跑通**（旧插件默认区域即 `ov`） | `account.py:REGIONS`；`processing.py:BASE`；`STUDIO-WORKSPACE.md` |

补充：官方 DCC Bridge 是 CN-only（`login_regions.py` 两区都写 `bridge: "cn_only"`），但导入走本地 60630 Bridge，不依赖官网开关，UI 不必重建。

### 1.1 旧插件 API 模式是怎么做的（本节为 19:18 新增）

| 层 | 旧插件 0.6.2 实现 | 出处 |
|---|---|---|
| 模式切换 | 顶部 `QTabBar`（Studio 模式 / API 模式 / 导入服务 / 账号）+ `QStackedWidget` **换整页**；`QSettings("TripoMaxAI","Workspace")` 持久化 `interfaceMode`，**首次默认 api** | `ui/panel.py:66-72, 161-198`；`PROJECT.json:workspaceModes` |
| 区域 + Key | `AccountDialog`：区域下拉（国内/国际）+ Key（密码回声）+ 清除本区域 Key；DPAPI 加密存 `%LOCALAPPDATA%/TripoMaxAI/account.json`；每区域独立 Key，**只向所选区域发认证、不探测另一区域、遇错不自动切区** | `ui/account.py`；`account.py`；`ACCOUNT-SETTINGS.md` |
| 创建链 | `providers.py` v2 `/v2/openapi`（`balance` / `task` / `submit`）+ `generation.py`；`generation_v3.py` 继承 v3：text/image/multiview-to-model、image-to-multiview | `generation_v3.py:9-67` |
| 后处理 v3 | `processing.py` ROUTES：`/files`、`/mesh/uv`、`/models/texture`、`/mesh/segment`、`/mesh/complete`、`/mesh/decimate`、`/animations/rig-check`、`/animations/rig`、`/animations/retarget`、`/models/convert`（FBX + `3dsmax` 预设） | `processing.py:24-27` |
| 任务状态机 | `generation_tasks.py` / `processing_tasks.py` / `mesh_tasks.py`：submit → queued → 轮询 `task` → `convert_fbx` → 下载导入；`SubmissionUnknown` 在提交结果未知时**不自动重发** | `processing.py:50-57, 89-94` |
| 区域绑定护栏 | 任务记录带 `region`；历史/下载/转换/绑骨沿用原任务区域；**执行中的请求持有不可变凭据快照**，切界面不改请求目标 | `ACCOUNT-SETTINGS.md §18`；`generation_tasks.py:25-27` |
| API 功能页 | 12 页：图片 / 模型 / 部件拆分 / 部件补全 / 重拓扑 / 展UV / 贴图 / 局部重绘 / 纹理放大 / PBR / 绑定 / 动画，另有只读任务 ID 框与任务历史 | `ui/panel.py:128-156`；`PROJECT.json:navigationPages` |

**两处更正（上一版按 `API-V3-COVERAGE.md` 文档调研判错）**：

1. **展 UV 不是 API 缺口**：`processing.py` 的 ROUTES 里就有 `/mesh/uv`，`STUDIO-WORKSPACE.md:14` 明确「保留 Smart UV、展开预览及严格单网格 UV1 回写」。文档调研只看了官方端点清单，没看旧插件代码。
2. **Studio 专属缺口是 3 个不是 4 个**：`PROJECT.json:studioOnlyTools` = `brush_repaint` / `texture_upscale` / `standalone_pbr`。局部重绘在 API 模式有「成功拆分任务 + 实际 part_names + 文字描述 → models/texture」的按部件限定路径（`STUDIO-WORKSPACE.md:16`），缺的只是**像素级画笔**；纯纹理放大与独立 PBR 工具才是真的没有。

结论：API 模式的「展UV / 局部重绘」入口**不该置灰**，只需在文案上说明与 Studio 的语义差异。

---

## 2. 能不能使用一种 UI：分层判定

四种模式改变的是**鉴权方式与数据通道**，不是「用户要做什么」。任务流始终是
`选功能域 → 填参数 → 提交（付费）→ 结果进资产库 → 导出 / 导入 3ds Max`，
四格完全相同，因此 UI 层可以完全共用。

| 层 | 四模式是否共用 | 说明 |
|---|---|---|
| 视觉令牌 / 四区骨架 | ✅ 100% 共用 | `tokens.css`、54/248/124/60 尺寸、零黑缝、顶栏同宽，一律不变 |
| 功能域 IA | ✅ 共用，仅可用态不同 | `catalog.ts` / `RailNav.vue` / `TaskPanel.vue` / `GenericPanel.vue` 不用改结构 |
| 生成 / 资产 / 导出业务 | ✅ 共用 | `Generate.vue` / `AssetList.vue` 只调 `model.*` / `assets.list` 白名单 action，不感知通道 |
| 模式元数据 | ✅ 共用一张表 | `web/src/studio/modes.ts` |
| 差异表达 | ⚠️ 条件渲染 | 顶栏徽标、下拉选中态、属性页诊断卡、按能力禁用入口 |
| 登录门 | ❌ 唯一需整块替换 | 见 §3.1 |
| Python 数据层 | ❌ 不共用（本来就不属于 UI） | 旧插件已提供两套客户端；按 `studio_channel.py:call(region, action, payload)` 边界隔离 |

**与旧插件的差别**：旧插件的 `QStackedWidget` 是「Studio 模式一整页 + API 模式一整页」，等于两套界面各自维护；`STUDIO-CHANNEL.md:20` 写的「界面可以共用」当时没落地。R1 的做法是把它落地：**一套外壳 + 一张模式表 + 一个能力矩阵**。

按 UI 单元逐个点名（14 个）：

| 判定 | 单元 | 改动量 |
|---|---|---|
| 完全共用（8） | `App.vue`、`RailNav.vue`、`TaskPanel.vue`、`Generate.vue`、`GenericPanel.vue`、`AssetList.vue`、`DccDrawer.vue`、`catalog.ts` | 0 行 |
| 小改 / 条件渲染（4） | `StudioShell.vue`、`Panel.vue`、`RightPanel.vue`、`tokens.css` | 增量，不改既有布局 |
| 整块替换（1） | `LoginGate.vue`（Studio 会话门 ↔ 区域+Key 门） | 换一个门组件 |
| 新增（1） | `modes.ts`（能力矩阵数据源） | 纯数据 |

**13/14 个单元共用或仅小改，只有登录门需要另一套实现。**

---

## 3. 哪些需要重新设计

### 3.1 登录门（唯一整块替换）

| | Studio 会话 | 开放 API |
|---|---|---|
| 形态 | `LoginGate.vue` 5 段状态机：`need_browser` → `need_phone`/`need_email` → `code_sent` → `needWindow` → 轮询 | 一张「区域 + API Key」卡 |
| 依赖 | 后台 Edge 9223 会话、CDP 脚本、代理内核、验证码 TTL | **直接沿用旧插件 `ui/account.py` 字段语义 + `account.py` DPAPI 存储**，不是新设计 |
| 需要新增 | 国外 Studio 的邮箱/密码分支与人工窗口引导 | Key 已保存/未设置状态、区域与 Key 绑定校验 |
| 不需要 | API Key、余额、上传签名 | 验证码、OAuth、会话探测、CDP |

做成 `LoginGateStudio.vue` / `LoginGateApi.vue` 两个实现 + 同一个 `authReady` 契约，由 `Panel.vue` 按 `mode.channel` 选择。门后的工作台完全一样。

### 3.2 能力矩阵与禁用态（新增一层，不是新增页面）

现有 `app.capabilities` 已回传 `actions / mutating / events / features`，前端再加一层由 mode 派生的能力表：

| 能力 | cn Studio | ov Studio | cn/ov API（旧插件） |
|---|---|---|---|
| 文本/图片/多视图生成 | ✅ 已接线 | ⚠️ 契约标 blocked，真机未验 | ✅ v2 + v3 双版本已跑通 |
| 展 UV | UI-only 禁用（M4 未接线） | 同左 | ✅ `/mesh/uv`（**上一版误判为缺口**） |
| 局部重绘 | 官网画笔 | 同左 | ⚠️ 按部件限定路径可用，无像素级画笔 |
| 纯纹理放大 / 独立 PBR | 官网专属 | 同左 | ❌ 无对应端点，置灰并说明 |
| 资产列表 / 导出导入 | ✅ Studio 资产 | ⚠️ 静态证据 | ✅ 任务 ID + `/models/convert` + 60630 Bridge |
| 动画绑骨 | UI-only 禁用 | 同左 | ✅ rig-check / rig / retarget |

必须区分两种「禁用」：**M4 未接线**（UI 复刻好了、action 没接）与 **通道无能力**（端点不存在）。文案不同，否则用户会以为只是没做完。

### 3.3 状态、计费与诊断文案

- 顶栏状态点：Studio = 会话在线 / API = Key 已保存，含义不同但不占更多宽度。
- 属性页：新增「工作台模式 / 通道·区域 / 接线状态 / 端点 / 鉴权 / 增减摘要」诊断卡（本轮已实现），顺带承载旧插件已有的「区域 · Key 已保存」状态行。
- 付费确认：Studio 说「消耗网页额度」，API 说「消耗 API credit（与网页会员不互通）」；**提交即计费、失败不自动重试、超时只接回不重提**四条不变——旧插件 `SubmissionUnknown` 已是这个语义。

---

## 4. 增加还是减少：逐格清单（19:18 修正）

以「国内 Studio」为基线（增 0 / 减 0）：

| 模式 | 增加 | 减少 / 禁用 | 净变化 |
|---|---|---|---|
| 国外 Studio | ① 邮箱/密码登录分支 ② 代理内核状态 + 人工窗口引导 ③ 国际站端点/会话区域提示 | ① 手机号验证码自动登录 ② OAuth 自动代填 ③ 未验证的付费动作 | **3 增 / 3 减**，四区零改动 |
| 国内 API | ①「区域 + API Key」账号卡 ② 只读任务 ID / 状态显示 ③ credit 计费文案 | ① Studio 5 段登录门 ② 验证码 / OAuth 控件 ③ 会话态 DCC 提示 ④ 像素级画笔重绘 ⑤ 纯纹理放大 ⑥ 独立 PBR 工具 | **3 增 / 6 减**，数据层零新增 |
| 国外 API | 同上 3 项 | 同上 6 项 | **3 增 / 6 减**，数据层零新增 |

**回答「增加还是减少」**：

- **四区骨架：既不增也不减**，这是「一种 UI」成立的基础。
- **Studio ↔ Studio：几乎零改动**，只有登录门分支与能力标签。
- **API 模式：UI 净减少，数据层零新增**。旧插件已经写好 Key/区域、余额只读、文件上传、task_id 轮询、区域绑定和 `SubmissionUnknown` 防重发，R1 只需要把它们的**状态可见性**搬进这套 UI；减掉的是整条会话登录链与 3 个 Studio 专属工具。上一版「增 4 类适配控件 / 减 7 项（含展 UV）」高估了工作量，也少算了现成资产。
- 推荐把 3 个 Studio 专属工具做成「置灰 + 说明」而非删除入口，图标栏项数不变，六个功能域不跳位。

若这三个工具对用户是刚需，API 模式仍需 Studio 会话兜底，等于两套数据层并存；即便如此 UI 仍只需一套，兜底发生在 Python transport 层。

---

## 5. 为什么本轮切换只是「界面声明」，以及真切换要做什么

| 事实 | 出处 |
|---|---|
| `CommandRouter(region=...)` 在面板启动时构造，前端没有切换入口 | `panel_web.py`、`commands.py:__init__` |
| `app.capabilities` 白名单里没有任何 `mode.*` / `session.region` action | `commands.py:_register` |
| 当前 `features.regions` 硬编码 `["cn"]` | `commands.py:_app_capabilities` |
| 前端铁律：能力发现以 Python 为唯一真相源 | `UI-INTEGRATION.md §4` |

**本轮**：下拉可切换、可持久化、顶栏与属性页即时反馈，但不调用任何 `invoke`、不产生云端任务。API 两项标「旧插件已跑通」并说明 R1 面板未接线。

**真切换所需工作（修正：不再是「从零写 REST client」）**：

1. 新增白名单 action `app.mode`（get/set），返回 `{ mode, region, channel, capabilities }`；
2. 把旧插件客户端包成 transport adapter 接进 `commands.py` 白名单（`providers.py` / `processing.py` / `generation_v3.py` / `*tasks.py`），**复用而非重写**；
3. 直接沿用旧插件护栏：区域绑定任务记录、不可变凭据快照、遇错不自动切区、`SubmissionUnknown` 不重发、余额只读探针；
4. 切换护栏：存在在途 `model.generate` / `asset.export` 时拒绝切换；`studioJobId`（Studio）↔ `task_id`（API）映射，保留「只接回不重提」；
5. **R1 web 面板真机验收**——旧插件跑通的是 Qt 面板，web 面板的 API 链路尚未验证。

---

## 6. 风险与护栏

| 风险 | 处理（多数旧插件已实现） |
|---|---|
| 跨区切换把 A 区凭据/任务发到 B 区端点 | ✅ 旧插件：每区域独立 Key、只发所选区域、任务记录带 region、执行中请求持不可变凭据快照 |
| 网页 credit ≠ API credit | 计费文案区分，切换前显示余额来源；不自动换算、不自动重提 |
| 提交结果未知导致二次扣费 | ✅ 旧插件 `SubmissionUnknown` 已实现「核对平台任务，不能自动重发」 |
| 国外 Studio 需代理内核，且 `text.*` / `asset.*` 被标 blocked | 未真机验证前保持禁用，不因下拉选中而放开 |
| v2 已停用、国内 v3 base 待确认 | 旧插件两者都在用；真切换前用 `providers.py:balance` 只读探针复核当前有效性 |
| 官网改版 | 只影响 Python 页面脚本，不影响本套 UI |

---

## 7. 本轮落地与验收

| 项 | 实现 |
|---|---|
| 下拉内容 | **顶栏按钮直显当前模式**（19:30 口径，不再写死「3D 工作台」）；点开按「Studio 会话 / 开放 API」分组列出 4 项，每项含端点、鉴权、接线标签（已接线 / 部分接线 / **旧插件已跑通**） |
| 切换反馈 | 顶栏按钮随模式改名 + 紧凑状态徽标（已接线 / 部分 / 旧插件，黄 / 灰 / 绿三态）、下拉选中态、属性页 6 张诊断卡与增减摘要 |
| 持久化 | `localStorage['tripo.ws.mode.v1']`，隐私模式静默退回默认 `cn-studio` |
| 关闭方式 | 点选 / 点外部 / Esc，无全屏 toast |
| 边界 | `Generate.vue` / `AssetList.vue` script 与 template 零改动；未新增 action、未改 Python、未提交付费任务 |

验收断言（Playwright）：`.ws-mode__option == 4`、分组 == 2、浮层不越视口；按钮文本 `国内 Studio → 国外 API → 国内 Studio` 且不含「3D 工作台」；点「国外 API」后状态徽标 `旧插件`、存储 `ov-api`、浮层关闭；属性页 `data-state="legacy"` 存在且无横向溢出；点回「国内 Studio」恢复基线。

---

## 8. 一句话回答

**四种模式可以用一种 UI**：`STUDIO-CHANNEL.md` 六周前就写了「界面可以共用」，旧插件实现却用 `QStackedWidget` 换了两个整页工作区；R1 把它压成一套四区外壳 + 能力矩阵，14 个单元里 13 个共用或仅小改，只有登录门要换成「区域 + Key」卡。**旧插件 API 模式已跑通**，所以 API 两格数据层零新增、UI 净减少（增 3 类状态件 / 减 6 项），真正的活只剩把现成客户端接进 web 面板的命令契约。
