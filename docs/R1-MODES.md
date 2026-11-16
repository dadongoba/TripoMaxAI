# R1 工作台四模式：UI 复用性分析

状态：**设计分析 + 界面切换器实现（2026-11-16）**。用户口径：「3D 工作台切换的下拉框内容改为国内 Studio / 国外 Studio / 国内 API / 国外 API 四种模式，并分析这些模式能不能使用一种 UI，哪些需要重新设计，增加还是减少」。

本文结论只依据仓库内已有证据，未发起任何付费任务、未调用任何真实 API、未在 3ds Max 真机验证。

---

## 0. 结论先行

| 问题 | 结论 |
|---|---|
| 能不能用一种 UI | **能。四种模式共用同一套四区外壳**（顶栏 / 图标栏 54px / 任务面板 248px / 资产库 124px），差异用「一张模式表 + 能力矩阵 + 条件渲染」表达，**不复制页面** |
| 哪些必须重新设计 | **只有 3 处，且都是小件替换**：① 登录门（整块换）② 能力/禁用态映射 ③ 状态与计费文案。四区骨架、视觉令牌、命令契约一律不动 |
| 增加还是减少 | **净减少**。相对当前「国内 Studio」基线：国外 Studio 增 3 减 3；两种 API 模式各 **增 4 类 / 减 7 项** —— 减掉的是 5 步会话登录门、验证码/OAuth、DCC 会话提示和 4 个 Studio 专属工具 |
| 现在能不能真切换 | **不能，本轮只做 UI 声明**。Python 侧 `CommandRouter(region=...)` 在启动时构造，命令契约里没有切换 action；未接线的模式明确标注，不发起任何请求 |

> 前提：模式必须建模为**数据层能力矩阵**，而不是四份页面。按模式复制 UI 会让端点/登录变更改四处，直接违背 [UI-INTEGRATION.md](UI-INTEGRATION.md) 「UI 与官网解耦、前端不碰业务」的分层铁律。

---

## 1. 四模式 = 区域 × 通道 的 2×2 矩阵

| 模式 | 区域码 | 通道 | 端点 | 鉴权 | 计费口径 | 接线状态 | 证据 |
|---|---|---|---|---|---|---|---|
| 国内 Studio | `cn` | Studio 会话（R5） | `studio.tripo3d.com` | 手机号 + 短信验证码（TTL 300s，可自动） | 网页会员 credit | **已接线**（当前基线） | `login_regions.py:HOSTS/CN_CAPABILITIES`；`commands.py:features.regions=["cn"]` |
| 国外 Studio | `ov` | Studio 会话（R5） | `studio.tripo3d.ai` | 邮箱 + 密码/验证码；6 个 OAuth 仅人工窗口（TTL 600s） | 网页会员 credit | **部分接线**：只读探针 + `assets.list` 静态证据；`text.*` / `asset.*` 在契约里是 `blockedActions`；需插件代理内核，真机未验 | `contracts/studio-channel.json:international`；`login_regions.py:OV_CAPABILITIES`；`docs/STUDIO-INTL.md` |
| 国内 API | `cn` | 开放 API（R4） | `openapi.tripo3d.com/v3`（`api.tripo3d.com/v2/openapi` 已于 2026-11-01 停用） | API Key，DPAPI 加密保存 | API credit（≈¥0.07/credit，与网页额度**不互通**） | **未接线**：R4 于 2026-11-14 裁定出局；国内 v3 base 待控制台确认 | `account.py:REGIONS`；`API-V3-COVERAGE.md §1/§4`；`BRANCH-ROUTES.md §6` |
| 国外 API | `ov` | 开放 API（R4） | `openapi.tripo3d.ai/v3` | API Key，DPAPI 加密保存 | API credit | **未接线**：v3 端点对照为文档级，零真实调用 | `API-V3-COVERAGE.md §2/§3`；`processing.py:BASE`；`BRANCH-ROUTES.md §6` |

补充事实：官方 DCC Bridge 是 **CN-only**（`login_regions.py` 两个区域都写 `bridge: "cn_only"`），所以「发送至 3D 软件」抽屉在三种非国内模式里的语义需要重新确认——但导入链走的是本地 60630 Bridge，不依赖官网开关，UI 不必重建。

---

## 2. 能不能使用一种 UI：分层判定

四种模式改变的是**鉴权方式与数据通道**，不是「用户要做什么」。用户任务流始终是：
`选功能域 → 填参数 → 提交（付费）→ 结果进资产库 → 导出 / 导入 3ds Max`。
这条流程在四格里完全相同，因此 UI 层可以完全共用。

| 层 | 四模式是否共用 | 说明 |
|---|---|---|
| 视觉令牌 / 四区骨架 | ✅ 100% 共用 | `tokens.css`、54/248/124/60 尺寸、零黑缝、顶栏同宽，一律不变 |
| 功能域 IA（6 域 10 项） | ✅ 共用，仅可用态不同 | `catalog.ts` / `RailNav.vue` / `TaskPanel.vue` / `GenericPanel.vue` 不用改结构 |
| 生成 / 资产 / 导出业务 | ✅ 共用 | `Generate.vue` / `AssetList.vue` 的 script 不感知通道，只调 `model.*` / `assets.list` 白名单 action |
| 模式元数据 | ✅ 共用一张表 | `web/src/studio/modes.ts`：4 条记录 + 分组 + 增/减清单，UI 只读取 |
| 差异表达 | ⚠️ 条件渲染 | 顶栏模式徽标、下拉选中态、属性页诊断卡、按能力禁用入口 |
| 登录门 | ❌ 唯一需整块替换 | 见 §3.1 |
| Python 数据层 | ❌ 不共用（本来就不属于 UI） | Studio 会话 transport vs REST client + Key，按 `contracts/studio-channel.json` 的 `call(region, action, payload)` 边界隔离 |

按 UI 单元逐个点名（14 个）：

| 判定 | 单元 | 改动量 |
|---|---|---|
| 完全共用（8） | `App.vue`、`RailNav.vue`、`TaskPanel.vue`、`Generate.vue`、`GenericPanel.vue`、`AssetList.vue`、`DccDrawer.vue`、`catalog.ts` | 0 行 |
| 小改 / 条件渲染（4） | `StudioShell.vue`（下拉 + 徽标）、`Panel.vue`（持模式状态）、`RightPanel.vue`（诊断卡）、`tokens.css`（仅新增下拉样式） | 增量，不改既有布局 |
| 整块替换（1） | `LoginGate.vue`（Studio 会话门 ↔ API Key 门） | 换一个门组件，不是换工作台 |
| 新增（1） | `modes.ts`（能力矩阵数据源） | 纯数据 |

**结论：13/14 个单元共用或仅小改，只有登录门需要另一套实现。** 一套 UI 成立。

---

## 3. 哪些需要重新设计

### 3.1 登录门（唯一整块替换）

| | Studio 会话（ cn / ov ） | 开放 API（ cn / ov ） |
|---|---|---|
| 形态 | `LoginGate.vue` 现有 5 段状态机：`need_browser` → `need_phone`/`need_email` → `code_sent` → `needWindow` → 登录态轮询 | 单个 API Key 输入 + DPAPI 保存 + 余额只读探针 |
| 依赖 | 后台 Edge 9223 会话、CDP 脚本、代理内核、验证码 TTL | `account.py` 已有 `REGIONS` / `resolve_credential` / `save` / `clear` |
| 需要新增 | 国外 Studio 的邮箱/密码分支与「人工窗口」引导 | Key 有效性/余额显示、区域与 Key 绑定校验 |
| 不需要 | API Key、余额、上传签名 | 验证码、OAuth、会话探测、CDP |

**设计要点**：做成 `LoginGateStudio.vue` / `LoginGateApi.vue` 两个实现 + 同一个 `authReady` 契约，由 `Panel.vue` 按 `mode.channel` 选择。门后面的工作台完全一样。

### 3.2 能力矩阵与禁用态（新增一层，不是新增页面）

现有 `app.capabilities` 已经回传 `actions / mutating / events / features`，前端应再加一个由 mode 派生的 `capabilities`：

| 能力 | cn Studio | ov Studio | cn/ov API |
|---|---|---|---|
| 文本/图片生成 | ✅（已接线） | ⚠️ 契约标记 blocked，真机未验 | ✅ 文档覆盖，未实测 |
| 资产列表 / 导出导入 | ✅ | ⚠️ `assets.list` 有静态证据 | ⚠️ 需 `task_id` 轮询与 `/v3/files` 适配 |
| 智能 UV | UI-only 禁用（M4 未接线） | 同左 | ❌ **API 无对应端点** |
| 局部重绘 / 贴图放大 / 独立 PBR | UI-only 禁用 | 同左 | ❌ **API 无对应端点** |
| 动画绑骨 | UI-only 禁用 | 同左 | ⚠️ rig / retarget 覆盖，动作源待真测 |

必须区分两种「禁用」：**M4 未接线**（UI 复刻好了、action 没接）与 **通道无能力**（端点不存在）。两者文案不同，否则用户会以为只是还没做完。

### 3.3 状态、计费与诊断文案

- 顶栏状态点：Studio = 会话在线 / API = Key 有效，含义不同但不能占更多宽度（现已是圆点 + title）。
- 属性页：新增「工作台模式 / 通道·区域 / 接线状态 / 端点 / 鉴权 / 增减摘要」诊断卡（本轮已实现）。
- 付费确认弹窗：Studio 说「消耗网页额度」，API 说「消耗 API credit（余额见控制台）」；**提交即计费、失败不自动重试、超时只接回不重提**四条不变。

---

## 4. 增加还是减少：逐格清单

以「国内 Studio」为基线（增 0 / 减 0）：

| 模式 | 增加 | 减少 / 禁用 | 净变化 |
|---|---|---|---|
| 国外 Studio | ① 邮箱/密码登录分支 ② 代理内核状态 + 人工窗口引导 ③ 国际站端点/会话区域提示 | ① 手机号验证码自动登录 ② OAuth 自动代填 ③ 未验证的付费动作 `text.*` / `asset.*` | **3 增 / 3 减**，四区零改动 |
| 国内 API | ① API Key 输入 + DPAPI 保存 + 余额只读探针 ② credit 计费确认 ③ `/v3/files` 上传 + `task_id` 轮询适配 ④ 四个「无对应端点」说明 | ① Studio 5 段登录门 ② 验证码 / OAuth 控件 ③ 会话态 DCC 提示 ④ 智能 UV ⑤ 局部重绘 ⑥ 贴图放大 ⑦ 独立 PBR | **4 增 / 7 减**（按类合并为「减 3 类 + 4 工具」） |
| 国外 API | 同上 4 项 | 同上 7 项 | **4 增 / 7 减** |

**回答「增加还是减少」**：

- **四区骨架：既不增也不减**，这是「一种 UI」成立的基础。
- **Studio ↔ Studio：几乎零改动**，只有登录门分支与能力标签，属「替换」而非「增减」。
- **API 模式：净减少**。减少的是一整条会话登录链和 4 个 Studio 专属工具；增加的是 4 类数据层适配控件，且全部集中在「设置/诊断」区域，不占任务面板空间。
- 若把 4 个 Studio 专属工具做成「置灰 + 说明」而不是删除入口，则视觉上**不减少图标栏项数**，用户仍能看见完整 IA —— 这是推荐做法，避免六个功能域在不同模式下跳位。

一个反向风险：如果展 UV / 局部重绘 / 纹理放大 / 独立 PBR 对用户是刚需，API 模式仍需 Studio 会话兜底，等于**两套数据层并存**。即便如此，UI 仍只需一套，因为兜底发生在 Python transport 层（`studio_channel.py` 的 `call(region, action, payload)` 边界），不进 `web/src`。

---

## 5. 为什么本轮切换只是「界面声明」

| 事实 | 出处 |
|---|---|
| `CommandRouter(region=...)` 在面板启动时构造，前端没有切换入口 | `src/tripo_max_ai/ui/web/panel_web.py`、`commands.py:__init__` |
| `app.capabilities` 白名单里没有任何 `mode.*` / `session.region` action | `commands.py:_register` 段 |
| 当前 `features.regions` 硬编码 `["cn"]` | `commands.py:_app_capabilities` |
| 前端铁律：能力发现以 Python 为唯一真相源，不在前端硬编码功能开关 | `UI-INTEGRATION.md §4` |

因此实现选择：**下拉可切换、可持久化、顶栏与属性页即时反馈，但不调用任何 `invoke`、不产生云端任务**。未接线模式在下拉里带「部分接线 / 未接线」标签，浮层底部固定一句「切换仅改变界面模式声明；数据层仍由宿主启动参数决定」。

要让切换真正生效，后端需要（**本轮未做，列出供排期**）：

1. 新增一个白名单 action `app.mode`（get/set），返回 `{ mode, region, channel, capabilities }`；
2. Python transport 按 channel 选择 `studio_browser_transport` 或 REST client，并保证同一时刻只有一个通道在跑付费任务；
3. 切换护栏：存在在途 `model.generate` / `asset.export` 时拒绝切换；跨 region 时清理/隔离会话与 jobId 命名空间；
4. 接回标识映射：`studioJobId`（Studio）↔ `task_id`（API），保留「只接回不重提」；
5. 区域 ↔ Key / 会话绑定校验：不能用 cn 凭据打 ov 端点；
6. 真机 + 真实 Key 的端到端验收（先 0 积分余额只读探针，再最小生成任务）。

---

## 6. 风险与护栏

| 风险 | 处理 |
|---|---|
| 跨区切换把 A 区会话的 jobId 发到 B 区端点 | 切换前检查在途任务；job 记录带 region/channel，接回时校验一致 |
| 网页 credit ≠ API credit | 计费文案区分，切换前显示余额来源；不自动换算、不自动重提 |
| 国外 Studio 需代理内核，且 `text.*` / `asset.*` 被标 blocked | 未真机验证前保持禁用，不因下拉选中而放开 |
| v2 已停、国内 v3 base 未确认 | `modes.ts` 只写 v3；国内端点标注「待控制台确认」，不写死猜测值 |
| DCC Bridge 官方 cn_only | 本地 60630 导入链不依赖官网开关；抽屉文案按模式提示，不删功能 |
| 官网改版 | 只影响 Python 页面脚本，不影响本套 UI —— 这正是「一套 UI」的收益 |

---

## 7. 本轮落地与验收

| 项 | 实现 |
|---|---|
| 下拉内容 | 「3D 工作台 ▾」点击展开，按「Studio 会话 / 开放 API」分组列出 4 项，每项含端点、鉴权、接线标签 |
| 切换反馈 | 顶栏 `国内·Studio` 徽标（已接线黄 / 部分接线灰 / 未接线虚线）、下拉选中态、属性页 6 张诊断卡与增减摘要 |
| 持久化 | `localStorage['tripo.ws.mode.v1']`，隐私模式下静默退回默认 `cn-studio` |
| 关闭方式 | 点选 / 点外部 / Esc 关闭，无全屏 toast（沿用 §5.3 的连接反馈口径） |
| 边界 | `Generate.vue` / `AssetList.vue` script 与 template 零改动；未新增 action、未改 Python、未提交付费任务 |
| 设计文档 | 本文件；`R1-UI-REPLICA.md §5.5` 记录 UI 口径 |

验收断言（Playwright）：`.ws-mode__option == 4`、分组 `== 2`、浮层不越视口；点「国外 API」后徽标为 `国外·API`、存储值为 `ov-api`、浮层关闭；属性页 `data-state="planned"` 存在且无横向溢出；点回「国内 Studio」恢复基线。

---

## 8. 一句话回答

**四种模式可以用一种 UI**：把「模式」做成数据层能力矩阵，四区外壳、功能 IA、业务组件全部共用；只有登录门要换成另一套实现，能力禁用态和计费文案要条件渲染，其余都是**减少**（尤其 API 模式减掉整条会话登录链和 4 个 Studio 专属工具），新增的 4 类控件集中在设置/诊断区，不动主工作区。真正的通道切换是 Python 侧的活，本轮未接线、也未假装接线。
