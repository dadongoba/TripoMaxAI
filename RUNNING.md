# TripoMaxAI 0.6.2 开发版

本版包含四个 AI 工作流的界面、请求、任务记录与 Max 应用代码。**尚未在 Max 和真实云账户中验证这些新增流程。** 当前已打开的旧版面板不会自动更新。

## 安装

在 Max 2024 使用 Scripting → Run Script，选择本项目根目录的 `install.ms`，或将该文件拖入 Max 视口。保留整个项目目录，不要单独复制安装脚本。安装到用户 scripts/tripo_max_ai，配置独立 startup/tripo_max_ai_loader.py。安装时会先停止并备份旧的独立 Tripo Bridge，再停用它的 startup loader 与宏；TripoMaxAI 是唯一插件，内置导入服务独占 60630。详见 [单一插件融合](docs/BRIDGE-MERGE.md)。插件数据在用户 scripts/TripoMaxAI_data。

再次安装先备份本插件旧文件，然后卸载本次面板并加载新版本。应看到标题 `TripoMaxAI · 0.6.2 开发版`。

## 功能说明

主界面不常驻显示功能说明。功能、参数或操作旁的问号使用原插件图标，点击后弹出对应说明；悬停只提示查看说明。切换创建方式后，其问号内容随之变化。输入要求、费用与应用限制都可在对应问号中查看，动态任务状态仍显示在主界面。

## 全局账号设置与任务

面板顶部点击“账号设置…”，选择 **国内 / 国际**，填写该区域的 API Key，点击“保存设置”。AI 创建、展UV、贴图、动画统一使用此设置，各功能不再重复输入。

国内、国际的 Key 分别保存。配置保存在 `%LOCALAPPDATA%/TripoMaxAI/account.json`，Key 使用 Windows DPAPI 按当前 Windows 用户加密；重启 Max 或重新安装插件后可继续使用。账号配置不放进项目或开发版安装包，不保存明文 Key，不自动读取 Studio 登录凭据。

切换区域只影响新建任务。历史任务的查询、下载、转换和后续绑骨/动作步骤均沿用该任务的提交区域及其对应 Key；任务列表标注区域。0.2.0 及以前没有区域字段的任务按当时固定的国际站处理。国内、国际需配置对应账户的 Key，切换不会把同一个 Key 静默发到另一站点。

生成、Smart UV、材质、绑骨、动作与转换均在用户点击对应按钮后提交。查询、停止等待不会重复提交生成。任务 ID、来源快照和结果在本地保存；停止等待只停止轮询。提交结果未知时核对平台记录，用“接回提交结果未知的任务 ID”恢复查询。

## 页面组织

采用左侧导航与底部固定黄色主按钮。顺序为：图片、模型、部件拆分、部件补全、重拓扑、展UV、贴图、局部重绘、纹理放大、PBR、绑定、动画、Studio。模型先选 H / P 类型后再选版本；图片使用独立模型与请求。

部件拆分、补全、重拓扑和按部件局部重绘已接入公开 API。画笔蒙版重绘、纯纹理放大、独立 PBR 工具明确走 Studio；可准备当前 Max 文件后在 Studio 手动上传，通过 Bridge 发送回 Max。具体操作与限制见 [工作区说明](docs/STUDIO-WORKSPACE.md)。

## AI 创建

- Max 内创建：选择文生模型、图生模型、多视图模型或单图生成四视图；填写描述或添加对应图片，点击生成，查询完成后下载。
- 四视图下载后填回图槽，检查后可继续生成模型。
- 模型若只有 GLB，显式发起 FBX 转换；转换完成后选择转换任务下载，再加入 Max 场景。

创建版本新增 H3.1（默认）、H3.0、P2 Preview、P1；H2 保留旧接口。H3 与 P 使用 v3 的生成、查询及 Max 预设 FBX 转换，历史任务按其原接口继续查询。

四边面、H3 超清几何、智能低模、分部件、独立贴图版本与质量、去光照、真实尺寸和生成 UV 随模型能力显示。参数不兼容会在提交前提示；面数上限随版本与拓扑变化。P 系列不提交 H3 专用参数。H3 / P 上传使用 PNG/JPEG，每张最多 20 MB。

## Tripo Studio

Studio 页当前显示原生资产列表，支持已有资产读取、筛选与翻页。登录及官网操作在独立 Edge 中进行。把模型放进 Max 工程有两条路：插件自己的「发送到 Max / 导出当前模型到 Max」直接下载后交给原版 importer 队列，不依赖 Bridge 小窗口；官网 ASSETS 面板的「导出」按钮则通过 60630 WebSocket 分块传输，必须保持那个小窗口开启。两条路的完整机制、取舍与未验证边界见 [导出模型到 Max 工程](docs/STUDIO-EXPORT-TO-MAX.md)。区域下拉可选「国际 Studio · 只读会话」，本机需启用内置代理才能访问国际站，详见 [国际版 Studio 接入](docs/STUDIO-INTL.md)。国内区功能详见 [原生 Studio 资产页](docs/STUDIO-NATIVE-ASSETS.md)。Studio 页的「连接 3ds Max」按钮会替你打开官网的 3ds Max Bridge 连接窗口，说明见 [连接 3ds Max Bridge 窗口](docs/STUDIO-BRIDGE-CONNECT.md)。

## 展UV

1. 选择 Max 模型，点击“准备当前模型”。
2. 选择是否烘焙已有贴图，点击“生成 UV”。输入最多 80,000 等效三角面。
3. 任务完成后下载 UV 展开图和模型；GLB 结果可显式转换成带 `3dsmax` 兼容预设的 FBX。
4. 导入结果预览分支，在 Max 检查。该分支保留服务返回的 UV 与重烘焙材质。
5. 需要回写时点击“仅将 UV1 应用到原对象”。只支持单网格与单结果严格对应，验证逐顶点位置、逐面角索引，通过 UV 粘贴修改器应用，保留原对象和原有修改器。仅回写 UV 会改变原材质贴图定位，不自动复制重烘焙材质。

## 贴图

1. 准备当前模型；选择文字描述（可附风格图）或贴图参考图。
2. 选择纹理版本、质量、PBR 与去光照参数，点击“生成贴图 / 材质”。
3. 完成后下载并导入结果预览分支；必要时先转换 FBX。
4. 可选择“复制结果材质到原对象”。支持 PhysicalMaterial、StandardMaterial、MultiMaterial；先验证逐顶点、面角、材质槽和 UV 对应。
5. 若结果 UV 已变化，需要明确勾选“同时应用结果 UV1”。材质以独立副本赋给目标对象，不改变其它对象共享的原材质。原对象上的旧材质将被替换，可使用 Max 撤销。

UV 或槽位不能对应时保留结果分支，不把整模型重新导入当成已完成材质回写。其它渲染器材质适配尚未实现。

## 动画

1. 准备当前模型，点击“检查模型是否可绑定”。
2. 选择通过检查的任务，设置骨架类型、Rig 版本和骨骼规范，点击自动绑骨。同源检查未通过时不发起绑骨。
3. 选择成功的绑骨任务，再选择该骨架支持的动作和原地选项，点击生成动作。
4. 直接请求带几何体的 FBX；若服务仍返回 GLB，使用显式 FBX 转换（保留动画、不减面、不重新打包 UV）。
5. 下载并“导入带骨架 / 动作的角色”，在 Max 时间轴播放、编辑和保存。

此路径导入独立动画角色；没有实现将动作无损套用到任意已有 Max 骨架。新版 Rig 的部分骨架类型目前没有文档列出的动作预设，界面不会编造可用动作。

## 手动验证

本轮没有启动、操作或测试 Max，没有提交任何真实云任务。安装与各项功能由用户手动验证。首次验证建议使用另存的 Max 场景副本；具体操作与当前限制见 docs/PROCESSING-WORKFLOWS.md。

## 0.4.2 布局调整

页面间距缩至 6 px，嵌套布局边距最多 5 px，表单行间距 4 px；缩小模型空白输入区与侧栏行高。页面内容靠上排列，不因窗口变高而拉开控件间距。保留底部固定主按钮、问号对齐与图片预览。未操作 Max，外观由用户手动确认。

## 生成页类型栏

图片页不显示类型切换栏及其问号；模型页仅显示高精度模型（H）、智能拓扑网格（P）。两页从左侧导航切换，返回模型页时保留上次 H / P 选择。下载图片的“用于高精度模型 / 智能拓扑网格”按钮仍会切到对应模型类型并填入参考图。

## Studio / API 模式（0.6.0）

Studio 改为自己的 Qt 资产界面，使用独立 Edge 会话及外部 Python，不加载 Max 的 QWebEngine。API 保留原工作区与全局 Key。默认国内 Studio，端口 9223，TripoMaxAI 内置导入服务为 60630。详情见 [原生 Studio 资产页](docs/STUDIO-NATIVE-ASSETS.md)。

0.6.0 时下载与自动发送按钮仍禁用，0.6.2 已接入真实导出链路（见下文）。已有网页生成、处理、发送功能可在独立 Studio 中操作。旧的网页精简与布局修补不再用于当前主页面。


0.5.1 已增加默认工作台页与九项工具入口，点击在独立 Studio 窗口打开。详见 [工作台入口](docs/STUDIO-WORKBENCH-ENTRIES.md)。


0.6.0 的 AI 创建页已写入 Studio 原生文生模型的提交、查询、导出、下载和导入队列代码，详见 [文生模型流程](docs/STUDIO-TEXT-WORKFLOW.md)。这是未运行验收的开发版，不代表其它 Studio 生成流程已经接通。


0.6.1 修复调试端口超时但未监听时不启动 Edge 的问题，并增加连接诊断。请先登录独立 Edge，再连接 / 刷新，确认会话已连接后才生成。详见 [连接修复](docs/STUDIO-CONNECTION-FIX.md)。

## 0.6.2 资产导出与传入 Max（2026-11-13）

Studio 资产页的「下载模型」「发送到 Max」已接入，不再是禁用占位按钮：

- 选中资产后点击任一按钮，会弹窗确认将创建**一次真实 Studio FBX 导出**，可能消耗导出额度或计费；浏览和翻页不会触发导出。
- 导出提交后每 8 秒查询一次进度；成功后自动通过 `download_with_name` 重新获取授权地址并下载，校验 ZIP / FBX 文件头，超过 2 GB 拒绝写入。
- 「发送到 Max」在下载完成后把文件交给内置导入队列；加入队列不代表已导入成功，仍需在 Max 确认几何与材质。
- 提交超时或结果未知时记为 submission_unknown，不重试、不自动重复导出；需先在 Studio 核对，再通过按钮重置本地状态。
- 代理运行时拆成两段：后台线程启动内核（订阅拉取最坏 50 秒，不占用 Max 主线程），Max 主线程用 Qt 定时器完成进程级注入；`NO_PROXY` 改为合并用户原有白名单，卸载时完整还原。详见 [本地代理运行时](docs/PROXY-RUNTIME.md)。
- 本版没有启动 Max、没有提交任何真实导出；代理内核与订阅已在本机做过只读连通性测试，但没有在 Max 进程内验证。导出参数接受情况、结果接收与代理对宿主其它插件的影响仍需用户手动验证。

## 0.6.2 国际版 Studio 只读会话（2026-11-13）

本机只读实测：**不通过插件，5 个 `*.tripo3d.ai` 域名全部超时；启用插件内置代理后，国际 Studio、官网与两个 API 主机均可访问**（401 / 404 是正常业务响应，不是连通失败）。测试只发匿名 GET，没有登录、没有生成、没有导出、没有消耗额度。

- 区域下拉的「国际 Studio · 只读会话」已可用：打开 / 复用独立 Edge、连接诊断、工作台导航、资产列表读取。
- 国际站前端的 176 个公开 chunk 命中同一套 `$request` + `/v2/studio/*` 接口面；这只是静态证据，登录态与响应字段尚未在 Max 中采样。
- 文生模型、导出、下载、发送到 Max 在国际区**明确拒绝**（UI 与会话进程各拦一次），避免误发付费任务。
- 代理健康检查地址从实测 TLS 断连的 `cdn.tripo3d.ai` 改为稳定返回 200 的 `www.tripo3d.ai`，否则 fallback 组会把所有节点误判为失败。

完整证据与未验收清单见 [国际版 Studio 接入](docs/STUDIO-INTL.md) 和 [只读记录](verification/studio-intl-readonly-0.6.2.json)。

## 可选后台 Studio 会话（0.6.2，默认关闭）

在 Studio 页「会话设置」勾选「后台运行」后，插件启动的独立 Edge 照常常驻，但所有顶层窗口（含官网 Bridge 小窗口）会按记录的 PID 隐藏，桌面与任务栏都不出现。默认不勾选时行为与之前完全一致。

- 只有登录、用户主动点开的官网工具 / 工作台、计费确认与排障会升窗；资产读取、生成、导出、下载、连接 Bridge 与诊断全部后台执行。
- 登录完成后「连接 / 刷新」读取资产成功会自动收回后台；也可用「显示窗口」「收回后台」「重新打开登录窗口」「退出后台会话」手动控制。
- 浏览器被关或 Edge 退出时，worker 内的看门狗用同一持久化 profile 自动重建并隐藏；登录态通常保留，但 Bridge 需重新连接，进行中的付费任务不会被自动重跑。
- 进程与状态：`data_root/studio_browser_profile`、`data_root/studio_session_state.json`（只存 PID，无凭证）；退出插件时关闭自己启动的隐藏 Edge，可勾选「退出插件后保留后台浏览器」。
- 不改动日常浏览器：独立 profile、不改默认浏览器与系统代理；代价是多一组 Edge 进程占用与 9223 端口。
- 验证边界：离线自检查 72 项 / 0 错误（`scripts/verify_background_session.py`），既有启动回归 9 项通过；**真机窗口隐藏、Bridge 心跳、WebGL 视口与自动恢复时序均未在 3ds Max 中验收**，详见 [后台会话设计](docs/STUDIO-BACKGROUND-SESSION.md) 第七节。

## 单插件融合与旧插件卸载

0.6.2 起 TripoMaxAI 是唯一插件。原独立 `Tripo3d_3dsMax_Bridge` 的全部能力已作为 `tripo_max_ai/upstream_bridge` 内置，本机 `127.0.0.1:60630` 导入服务由 `tripo_max_ai.bootstrap.register()` 启动、`unregister()` 停止；菜单与宏统一为 `TripoMaxAI` / `OpenTripoMaxAI`，宏动作指向主面板 `show_panel()`。

- 安装 `install.ms` 时，`install.py` 会先停止旧插件运行时、等待 60630 释放、备份其 startup loader 与宏到 `TripoMaxAI_data/legacy_bridge_backup/<stamp>/`，再写入惰性桩禁止其自启动，最后才启动内置服务。结果写入 `TripoMaxAI_data/bridge_merge.json`。**不删除旧文件**，可随时回滚。
- 需要彻底移除旧插件：在 Max 中运行项目根目录 `uninstall_legacy_bridge.ms`（同目录保留 `uninstall_legacy_bridge.py`）。它先停止旧服务、只移除名为 `Tripo Bridge` 的旧菜单，再备份并删除旧插件目录、旧 loader、旧宏；报告写入 `TripoMaxAI_data/legacy_uninstall_report.json`。**不触碰 TripoMaxAI 本体**。
- 卸载后请重启 3ds Max：此时只有一个插件、一个菜单、一个 60630 监听者。
- 详见 [单一插件融合文档](docs/BRIDGE-MERGE.md)；离线证据见 [融合自检查记录](verification/bridge-merge-static-0.6.2.json)。**真机接管 60630、官网 Bridge 小窗口连接与导出入队尚未在 Max 中验收。**

## 菜单持久化与一键安装反馈（0.6.2）

旧独立插件的菜单与宏曾被写进 Max 的用户 UI 配置（`MaxStartUI.mnux`、`usermacros/Tripo Bridge-OpenBridge.mcr`），所以重启后长驻；本插件此前只用 `menuMan.createMenu()` 在内存里建菜单、用 `macros.new()` 注册宏，两者都不落盘，于是出现「旧菜单还在、新菜单不在」。

本版新增 `tripo_max_ai/menu_persistence.py`（仅 Max 2022–2024 的 menuMan 路径）：

- 安装/启动时把 `TripoMaxAI` 菜单写入当前激活的 `.mnux`（`getMenuFile()` → `saveMenuFile()`），并从内存与磁盘配置中移除残留的 `Tripo Bridge` 条目。
- 覆盖前把原 `.mnux` 复制到 `TripoMaxAI_data/menu_backups/<stamp>/`；菜单文件无法解析或备份失败时**不写入**，只回退为原来的内存菜单，不破坏用户 UI 配置。
- 在 `usermacros` 写入 `TripoMaxAI-OpenTripoMaxAI.mcr`（幂等，内容不同时先备份），保证菜单项指向的宏重启后仍存在。
- `install.ms` 恢复一键安装的可见反馈：成功弹窗、失败弹窗（`getCurrentException()`）；`installation.json` 新增 `menu` 字段记录只读复核结果（内存菜单 / 磁盘配置 / 宏文件）。
- 2025+ 的 CUI `#cuiRegisterMenus` 路径未改动，也未实测；本修复只针对 3ds Max 2024。

离线证据见 [菜单持久化自检查](verification/menu-persistence-static-0.6.2.json)。**真机重启后菜单是否长驻、`.mnux` 是否被 Max 正确保存、菜单点击是否打开主面板，仍需在 Max 中验收。**

### 重启报错修复（2026-11-14，0.6.2 第二个补丁）

重启后点击菜单报 `ModuleNotFoundError: No module named 'tripo_max_ai'`：3ds Max **忽略 startup 目录中的 `.py`，只执行 `.ms`**（Autodesk *Creating Startup Scripts*），此前的 `tripo_max_ai_loader.py` 从未在重启时运行，`sys.path` 与 `register()` 双双缺位。修复新增 `TripoMaxAI_startup.ms` 启动桥（`python.ExecuteFile` 调 loader）、`tripo_max_ai/launcher.py` 自引导宏入口（自己补 `sys.path`，必要时就地注册），并把磁盘宏与运行时宏统一指向 launcher；`startup_status.json` / `launcher_status.json` 用于无 GUI 验收。`hotfix.ms` 可在当前会话免重启生效。详见 [融合文档第 8 节](docs/BRIDGE-MERGE.md)。

## 单一面板与登录后自动连接（0.6.2，2026-11-14）

此前融合只合并了服务，UI 仍是「一个插件、两个窗口」：主面板与 Studio 页里的两个按钮会调 `show_bridge_panel()` 弹出独立的 Bridge dock。本版把上游导入服务的内容 widget 直接嵌进主面板第三个页签「导入服务」；融合模式 `embed_panel=True` 时上游 shell 不再 `addDockWidget`，两个旧按钮改为切到该页签，`BridgeAdapter.show_bridge_panel()` 也只切页签（保留兼容别名）。**菜单、宏、60630 服务归属不变**。

自动连接分两层：插件侧 60630 服务本来就随 `register()` 自启；缺的是官网 DCC 开关。新增纯逻辑 `bridge_autoconnect.py` 看门狗：

- 只在**登录 / 会话就绪**后武装（资产读取成功、会话打开 / 工作台切换成功），绝不主动启动浏览器、不登录、不提交任务；国际站不启用。
- 武装后立即幂等点一次官网开关（`already_on` 不会误关）；瞬态失败按 2 / 5 / 10 / 20 / 30 秒退避，认证或区域错误停止并提示重新登录。
- 开关已开但 WS 20 秒未连上会再检查一次；从「已连接」掉线立即重连；60630 服务掉线时按 10 秒冷却幂等自愈。
- 会话设置里可关（`studioSessionAutoBridge`，默认开）；「立即连接 3ds Max」按钮保留手动兜底。

离线证据见 [单一面板与自动连接自检查](verification/single-panel-autoconnect-static-0.6.2.json) 与 [设计说明](docs/SINGLE-PANEL-AUTOCONNECT.md)。**真机行为（页签嵌入、登录后自动点开关、断联重连）尚未在 3ds Max 中验收**，需先在 Max 里运行 `hotfix.ms` 或重启。


## 国内 / 国际双区登录（0.6.2 实验分支，2026-11-14）

国内站与国际站的登录 UI **不同**：国内是手机号 + 短信验证码、官网无密码入口；国际是
邮箱验证码 + 邮箱密码、另有 6 种第三方登录。本轮按区各自实现可自动化的部分，其余一律
降级为同一个官网窗口由本人完成。详见 [双区方案](docs/DUAL-REGION-LOGIN.md)。

- **国内**：保持已验收的手机号验证码固定脚本；微信登录走 `session.reveal` 人工窗口；
  密码登录明确禁用（三阶段探针实锤官网无入口）；登录成功后既有看门狗自动连 Bridge。
- **国际**：新增 `login_regions.py`（能力矩阵）、`login_scripts_intl.py`（固定脚本）、
  `login_relay_intl.py`（状态机）、`ui/account_page_intl.py`（邮箱验证码 / 邮箱密码两种模式）。
  邮箱 + 密码完全基于实测 DOM；邮箱验证码第一步实测，第二步验证码框因「只读探针不真发码」
  未采样，改用多锚点定位 + 结构自检，任一歧义立即 `dom_changed` 转人工窗口。
- **容器**：账号页用 `QStackedWidget` 按区切换，**仍是单一 dock、不新增窗口**；
  worker / transport / UI 三层 region 门由能力矩阵统一裁定；Bridge 保持 cn-only。
- **凭据**：值走 CDP `callFunctionOn` 的 `arguments`（密码为两个有序参数），不拼进 JS；
  只在内存、离开控件即清空；不读 Cookie / Token；失败唯一自动动作是 `reveal`，不重试。

证据：[国际四阶段只读探针](verification/login-page-probe-intl-0.6.2.json)（独立 9334 端口、
独立 profile、短命本地代理内核，不发码不登录不读凭据）、
[国内三阶段探针](verification/login-page-probe-0.6.2.json)、
[双区自检查](verification/dual-region-login-static-0.6.2.json)（109 项 / 0 错 + 46 场景）。
全量离线自检与 **78 个单测**通过。**实验包已同步到 Max 2024 用户脚本目录**（190/190 manifest
校验、137 文件哈希一致，见 [现场同步证据](verification/max-site-sync-0.6.2.json)），
宿主侧预检 9 通过 / 0 失败（见 [预检记录](verification/max-site-precheck-0.6.2.json)）。
**3ds Max 进程内的 GUI 真机验收仍未完成**：本会话启动 `3dsmaxbatch.exe` 被许可授权拦截，
验收由用户本人在自己的 GUI Max 会话里独立执行与判定（`tools/acceptance_real_max.ms`），
助手不参与、不回读证据、不代写结论。主线 `0.6.2` zip / manifest 未改动。

**启动崩溃已修复（15:07）**：用户真机报 `PySide2.QtWidgets has no attribute 'QIntValidator'`。
两个账号页 3 处 validator 归属写错（应为 `QtGui`），且手机号上限超出 32 位 int；改为
`QtGui.QRegularExpressionValidator`。旧检查把 Qt 构造判 skip，从未构造 widget，
故 9 pass / 0 fail 未能发现。新增 `scripts/verify_qt_api_usage.py`（AST 归属扫描 +
offscreen 真实构造），PySide6 与真机同款 PySide2/Qt 5.15.1 各 12/12 通过；
双区自检 115/0、项目静态 499/0、78 单测全绿。详见
[双区方案「启动崩溃修复」](docs/DUAL-REGION-LOGIN.md) 与
[现场热修证据](verification/hotfix-qt-validators-0.6.2.json)。
实验包重建为 194 条目（哈希以 `releases/manifest-plugin-login.json` 为准），主线包哈希未变；现场 2 个 `.py` 已备份并覆盖，
**需用户本人重启 Max 才生效**（助手未启动/操作/重启 Max）。
