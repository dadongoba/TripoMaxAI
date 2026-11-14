# UI 分支路线与探针计划（设计稿，未实施）

状态：**已定线（2026-11-14）**。G1 闸口通过，**R1 转主线**并已完成 M0 骨架真机验收（`verification/web-m0-real-max.json` 8/8 + 人工三项确认）；R2/R3 作为降级候选保留文档不实施，R4 出局，R5 仅作数据层。本文档保留候选线路与探针记录，供后续追溯。背景硬需求（2026-11-14 用户裁定）：**插件 UI 必须是自建、可 DIY 的**，不套 Studio 网页的样子；网页外壳路线（外挂 Edge + CDP 代点）仅保留为数据层候选与回退基线，不再作为 UI 方案。

## 1. 硬需求与既有约束

| 项 | 内容 | 来源 |
|---|---|---|
| UI 自建可 DIY | 前端样式交互完全自主，UI 迭代不随 Studio 改版 | 用户裁定 2026-11-14 |
| Max 内嵌 Qt | PySide2 / Qt **5.15**，且 QtWebEngine 5.15.1.29 有图片渲染问题记录 | `PROJECT.json.studioRenderingIssue`，当时决策为 `native_UI_no_embedded_website` |
| 启动链 | 3ds Max startup 目录只执行 `.ms`，`.py` 被忽略 | `docs/BRIDGE-MERGE.md` 第 8.1 节 |
| 已验收资产 | Bridge 60630 导入链、单一 dock 面板、菜单持久化 | `docs/BRIDGE-MERGE.md`（真机门槛仍未全过） |
| 数据层现状 | Studio 会话 = 无头 Edge + CDP 固定模板脚本，登录难题见 `docs/PLUGIN-LOGIN-DESIGN.md` | 0.6.2 |
| 官方 API | v3 REST，credit 计费；v2 已于 2026-11-01 停止接受请求 | 官方文档；与 Studio 会话不是同一体系 |

## 2. 候选线路总览

UI 层（自建前端装进什么容器）与数据层（Studio 会话 / 官方 API）是两个独立维度，分别决策。

| 编号 | 层 | 方案 | 开源参照 | 状态 |
|---|---|---|---|---|
| R1 | UI | 自建 Web 前端 + auroraview `QtWebView` 停靠进 Max | [loonghao/auroraview](https://github.com/loonghao/auroraview)（Rust+Python，pip 装） | **主线（G1 通过，M0 已验收）** |
| R2 | UI | 自建 Web 前端 + C++ gup 内嵌 WebView2 | [cl0nazepamm/maxjs](https://github.com/cl0nazepamm/maxjs)（MIT，Max 2026 实机可用）；MaxAgent（闭源，示范 .gup + WebView2Loader.dll 分发） | 降级候选，不实施（R1 已成立） |
| R3 | UI | 自建 Web 前端 + 独立外窗（auroraview HWND / pywebview） | 同 R1 | 降级候选（仅 R1 停靠失效时启用） |
| R4 | 数据 | 官方 API v3 直调（登录退化为 API Key） | [VAST-AI-Research/tripo-3d-for-blender](https://github.com/VAST-AI-Research/tripo-3d-for-blender)（MIT，官方样板） | **出局**：2026-11-14 用户裁定不实施，避免浪费资源（详见 G3） |
| R5 | 数据 | 现有 Studio 后台会话（无头 Edge + 固定模板脚本） | — | 现状，作对照与回退 |
| 淘汰 | UI | 嵌入 Studio 页面（WebView2 / QtWebEngine 套壳） | — | 违背「UI 自建」硬需求，出局 |
| 淘汰 | UI | QtWebEngine 直接嵌自建页面 | — | 撞 `studioRenderingIssue` 已记录的 5.15 渲染问题，不重蹈 |

## 3. R1：auroraview 停靠（首选）

原理：auroraview 在 Windows 上基于 wry/WebView2（系统 Edge 内核），其 Qt 模式声称可在 3ds Max 内做 `QDockWidget` 可停靠面板，`bind_api` 支持 JS ↔ Python 双向调用。若成立，自建 Vite 前端可整体复用，UI 层与数据层经 `bind_api` 桥接。

**关键风险（探针第一优先）**：auroraview 的 Qt 模式底层必须是 **WebView2**，而不是 QtWebEngine 5.15 —— 若是后者，直接复现 `studioRenderingIssue` 的图片渲染问题，线路出局。

### 探针

| 编号 | 内容 | 通过标准 | 失败处置 |
|---|---|---|---|
| P0 环境普查 | Max 2024 内 Python / PySide2 版本、是否自带 QtWebEngine、auroraview wheel 与 Max Python 的 ABI 兼容性 | 全部记录在案，无硬冲突 | ABI 不兼容 → 直接降 R3（外窗不需要 Max 内 Python 装包也可走子进程） |
| P1 内核独立起 | Max 外先 `run_standalone` 起 WebView2 加载本地页面 | 窗口正常渲染图片（针对渲染问题的最小复现用例） | 渲染失败 → 出局，转 R2 评估 |
| P2 停靠嵌入 | Max 内以 `dcc_main_window()` 为父建 `QDockWidget`，WebView 作子件 | 可停靠、可浮动、关闭不崩、焦点正常、Max 主窗口无异常 | 停靠异常 → 降 R3 |
| P3 双向通信 | `bind_api`：JS 调 Python 打印并经 pymxs 创建一个测试盒子；Python 推事件回 JS | 双向均通，时延可接受 | 仅单向 → 记录限制，评估轮询降级 |
| P4 与现插件共存 | 与 `register()`/`unregister()` 生命周期、60630 服务、代理注入同进程共存 | 互不干扰；`unregister()` 后无残留窗口/进程 | 冲突 → 在生命周期钩子里显式接管，再验 |
| P5 真机门槛 | 重启 Max 后面板可重建、DPI 缩放、中文输入、多显示器 | 全过 | 按项记录 |

证据落 `verification/branch-routes-probe-r1.json`（沿用现有证据命名惯例），探针脚本放 `scripts/`，**P0–P1 可以先在 Max 外做，P2 起必须真机**。

### R1 探针进度（2026-11-14）

- **P0 通过**：Max 2024 内嵌 Python 3.10 + PySide2（含 QtWebEngine pyd，但 auroraview 底层是 **WebView2**/wry，不碰 QtWebEngine，渲染风险排除）；wheel `cp38-abi3-win_amd64` 与 Python 3.10 兼容；本机 WebView2 Runtime（EdgeWebView 157）在位。
- **P1 通过**：独立窗口可起、WebView2 运行时真实初始化（msedgewebview2.exe 子进程实证）、WM_CLOSE 干净退出。像素级渲染正确性留待 P2 目视确认。
- **新集成约束**：wry 0.54.4 对 `file://` URI 直接 panic（`InvalidUri`），自建前端必须由本地回环 HTTP 服务提供（与 Bridge 60630 同模式，需在 P4 验证端口共存策略）。
- 证据：`verification/branch-routes-probe-r1.json`；脚本 `scripts/probe_p1_auroraview.py` + `probe_p1_child.py`。
- **P2 通过（2026-11-14 真机）**：Max 2024 内 `QDockWidget` + auroraview `QtWebView` 停靠成功，用户目视确认渲染正常；抓图 `verification/p2-max-window.png` 显示探针页中文与配色正确；3dsmax 进程下实测出 msedgewebview2.exe 子进程。真机 import 复核：auroraview 0.5.11 在 Max Python 3.10.8 下导入成功，qtpy 识别 PySide2 / Qt 5.15.1。`bind_api` 挂载成功（JS 往返留给 P3）。
- R4 数据层对照已完成并按用户裁定出局：[官方 API v3 功能面对照表](API-V3-COVERAGE.md)。
- **P3 通过（2026-11-14 真机）**：JS↔Python 全链路往返——JS 经 `auroraview.api.create_box` 真实调用 pymxs 建盒（场景物体 0→1，探针 9 秒后自动删除）、`echo` 返回 `pong:js-to-py`、Python `eval_js` 推送被 JS 收到并回调 `report` 闭环。`roundtrip_complete=true`。
- **P4 通过（2026-11-14 真机）**：与现插件同进程共存无异常，60630 在停靠前后均正常监听，代理环境变量不受影响。register/unregister 生命周期卸载未测（避免打断现场，留单独一轮）。
- 证据：`verification/branch-routes-probe-p3-p4.json`（含桥真实键表）；脚本 `scripts/probe_p3_p4.py/.ms`、`verify_p3_p4.py`、`probe_p3_timing.py`（Max 外 A/B 对照实验）、`preflight_probe_p3_p4.py`（Max 外模块演练）。
- **新集成约束（P3 两轮失败换来，写代码前必读）**：
  1. `bind_api` 必须等页面 JS 活着之后再调——早绑定注入会落在被导航替换的旧文档，JS 侧只剩空 `api` 对象（`auroraview.api.* is not a function` 的根因，Max 外 A/B 对照实验已证）。就绪判据用页面 `fetch('/ready')` 回报，**不要用 `QtWebView.loadFinished` 信号——真机实测它不送达**。
  2. `QtWebView.bind_api` 签名只有 `(api, namespace="api")`，没有 `allow_rebind`（那是内层 core 的参数）。
  3. WebView2 用户数据目录被占用时创建失败 `HRESULT 0x8007139F`；Max 内外并存或同进程多面板必须各自独立 `data_directory`。
  4. `py_compile` 抓不到「编译期合法、运行期 NameError」的错（如改签名漏改函数体）；改动后先跑 `scripts/preflight_probe_p3_p4.py`（AST 摘掉 main() 后真执行模块并演练辅助函数），再进 Max。
- **Dock 容器规范（P6 手感探针定案，2026-11-14）**：`dock.setWidget(webview)` 裸放会让 WebView2 子 HWND 铺满客户区（`_core.py::resizeEvent` 里 `container.setGeometry(0, 0, width, height)`），dock 那 2–4px 的 resize 手柄被原生子窗口吃掉鼠标事件——表现就是「能停靠、能渲染，但拖不动也拉不大」。
  **必须**套一层 Qt 容器并留 8px 事件区：

  ```python
  container = QWidget(dock)
  layout = QVBoxLayout(container)
  layout.setContentsMargins(8, 8, 8, 8)   # 让出鼠标事件区，不要改成 0
  layout.setSpacing(0)
  webview = QtWebView(parent=container, ...)
  layout.addWidget(webview)
  dock.setWidget(container)
  ```

  四形态实测淘汰（用户逐个拖拽验证，轨迹 A→B→D→C→B）：
  | 形态 | 做法 | 结论 |
  |---|---|---|
  | A 基线 | 0 边距裸容器 | 最差，留作对照 |
  | **B 留边距** | 8px 容器 | **最顺畅，采用** |
  | C 宽分隔条 | B + 改 `QMainWindow::separator` 到 10px | 动 Max 全局样式，收益不稳，弃 |
  | D 浮动 | `setFloating(True)` | 拖拽缩放最顺，但不占 dock 位，不符合停靠诉求 |

  证据：`verification/p6-dock-ergonomics.json`；探针 `scripts/probe_p6_dock_ergonomics.py`。
- **正式集成设计已出**：[三层集成设计](UI-INTEGRATION.md)——自建前端 / auroraview 容器 / Studio 数据层的目录、`/ready` 握手、命令契约、端口分配与 M0–M5 分期。P5 随 M5 验收。

## 4. R2：C++ gup + WebView2（备胎）

原理：参照 max.js 的嵌入实现（WebView2 + HWND 重父 + 共享内存同步），为 Max 2024 编译 `.gup`。max.js 源码（MIT）可抄嵌入协议，但它是 Three.js 视口插件，剥离其渲染部分只取 WebView2 宿主骨架仍需 C++/CMake 功课。

- 成本：编译链、按 Max 版本分发 `WebView2Loader.dll`、每次 Max 大版本重编。
- 启动条件：**仅当 R1 的 P1/P2 失败且 R3 的「不停靠」不可接受**时立项；立项前先做「max.js 源码骨架可移植性评估」（离线，只读）。
- 探针沿用 R1 的 P2–P5 语义，容器换成 gup。

## 5. R3：自建前端 + 独立外窗（保底）

原理：auroraview HWND 模式或 pywebview 起一个独立窗口加载自建前端；不占用 Max 内 Python 环境（可起子进程），UI 仍是完全自建的，只是不停靠。与 Max 的通信走本地 HTTP/WS（可复用 60630 的套路，另开端口）。

- 优点：绕开 Max 内 Qt/ABI 全部不确定性，工程量最小。
- 代价：窗口分离、Alt-Tab 往返；失去 dock 吸附。**这正是现状路线的 UI 痛点，只是把「别人的网页」换成「自己的网页」**。
- 探针：仅 P1 + 通信 + 与 60630 并存，半天量级。

## 6. 数据层：R4 已出局，R5 为唯一数据层（2026-11-14 用户裁定）

原计划 R4（官方 API）与 R5（Studio 会话）并行测试；用户裁定 R4 不实施，避免浪费资源。以下对照表保留为决策依据。

UI 层决策（R1/R2/R3）不感知数据层，两者通过统一命令契约衔接（对齐 `contracts/studio-channel.json` 的既有语义）。

| 项 | R4 官方 API v3 | R5 Studio 会话（现状） |
|---|---|---|
| 登录 | API Key 输入框，DPAPI 加密存储（沿用现有账号设置层） | 无头 Edge + 验证码/密码代填（`PLUGIN-LOGIN-DESIGN.md` 全套难题仍在） |
| 功能面 | 以官方 v3 端点为准，需对照表确认覆盖本项目 7 个 primaryFeatures 与 studioOnlyTools（brush_repaint / texture_upscale / standalone_pbr 是否有等价物） | Studio 网页全部功能 |
| 计费 | credit 计费，独立于网页会员 | 网页账号体系 |
| 风险 | 功能面不足则仍需 R5 兜底 | CDP 脆弱性、官网改版、登录口径 cn/ov 不一致（已记录） |
| 测试 | 只读探针：列 v3 端点清单与 Studio 功能面对照表（离线可做），再付费小任务验证 | 沿用现有验收 |

R4 不要求立即替换 R5：可以先建对照表，功能面结论出来再定主备。

## 7. 决策闸口

| 闸口 | 时机 | 判定 |
|---|---|---|
| G1 | P0–P3 完成后 | **已判定（2026-11-14）**：P0–P4 全部通过 → **R1 转主线**。剩余 P5（重启保留）随正式集成一起验；P2 的「停靠态 HWND 非顶层窗口」结论在 P5 仍适用 |
| G2 | R3 主线落地后 | 若「不停靠」实际使用中成为高频痛点，重启 R2 评估 |
| G3 | R4 对照表完成后 | **已关闭（2026-11-14 用户裁定）**：R4 整体不实施——四个功能缺口（展UV/局部重绘/纹理放大/独立 PBR）注定它只能当备胎，双数据层契约与计费对接的工程量不划算。R5 为唯一数据层；对照表（[API-V3-COVERAGE.md](API-V3-COVERAGE.md)）保留为决策依据，将来重启 R4 时从 0 积分的 `GET /v3/account/balance` 只读探针起步 |

## 8. 验收边界

本文是设计稿：**未写任何实施代码，未运行任何探针，所有「声称可用」均来自上游文档与开源项目 README，未在本机 Max 2024 中复现**。探针顺序、证据文件名、真机门槛以本文为准；实施轮次须先补 P0/P1 的实测证据，再谈 UI 层选型。相关既有边界见 [开发版运行说明](../RUNNING.md) 与 [设计决策](DECISIONS.md)。
