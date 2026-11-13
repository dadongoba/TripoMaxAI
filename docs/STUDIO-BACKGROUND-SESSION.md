# 后台运行 Studio 浏览器：设计与实施（可选功能，默认关闭）

> **状态：设计已落地为 0.6.2 的可选功能，开关默认关闭；离线自检查通过，真机运行未验收。** 2026-11-13。
> 适用范围：国内区 / 国际区 Studio 会话（`studio.tripo3d.com` / `studio.tripo3d.ai`）与「独立 Edge + CDP 端口 9223」通路。
> 证据边界：依据为本项目源码静态阅读、2026-11-13 的只读 CDP / 公开前端采样，以及 `xiaoe-course-automation` 技能与其工具链源码的只读阅读。**没有启动浏览器、没有连接 60630、没有提交付费任务、没有修改 Max 场景。**

---

## 一、需求定义（最终口径）

用户口径，逐字对齐：

> **浏览器要照常打开并常驻，但窗口在桌面和任务栏（程序坞）里都不出现**；只有「登录」和「用户主动打开的前端功能」才把窗口显示出来，用完收回后台。其余动作一律不显示前端。

三个要点，缺一不可：

1. **浏览器进程要真实存在、页面上下文要真实存在** —— 不是消灭浏览器，也不是纯 Python 直连接口。
2. **「不显示」= 任务栏 / 程序坞也零残留** —— 不是最小化、不是不抢焦点、不是「窗口可见但置底」。
3. **显示是例外，且有明确白名单** —— 只有登录与用户主动打开的前端功能可以升窗，其余动作不得触发任何显示/激活行为。

口径修订记录：初版把需求理解成「headless 常驻 / 隐藏窗口」二选一，第二版误读成「窗口可留在任务栏、只是不置前」，**均已作废**，以本节及第四节为准。

### 「不显示」的四个层级

| 做法 | 桌面窗口 | 任务栏 / 程序坞 | 是否符合 |
|---|---|---|---|
| `SW_SHOWNOACTIVATE` + 置 Z 序底部 | 可见 | **有** | ❌ |
| `SW_MINIMIZE` 最小化 | 收起 | **有** | ❌ |
| `ShowWindow(hwnd, SW_HIDE)`（有头进程，逐个窗口隐藏） | 不可见 | **无** | ✅ **主路径 A** |
| `--headless=new`（无窗口实例） | 根本没有窗口 | 无 | ✅ 备选 B |

### 两条不可动摇的架构约束

决定性约束在 `src/tripo_max_ai/studio_browser_transport.py`：`assets.list`、`project.history`、`task.get`、`asset.export_limits`、文生模型提交、导出创建 / 查询，全部通过 `DISPATCH_JS` / `RPC_JS` 在**唯一官网页面**里执行 `window.useNuxtApp().$request(...)`；登录态、CSRF、请求客户端都在页面 JS 上下文里，插件刻意不读 Cookie / Token。FBX 下载虽在 Python 侧走 HTTP，但下载地址仍要页面给。

| 路线 | 判断 |
|---|---|
| 有头 Edge 常驻 + 窗口隐藏（A） | **采用**，登录/主动打开时显示，无需重启实例 |
| 真 headless 常驻（B） | **备选**，任务栏天然零残留，但登录切换要重启会话 |
| Python 直连 `/v2/studio/*` 以消灭浏览器 | **排除**：需自己持有凭证/签名，违背既有安全边界 |
| 用现有 60630 Bridge 会话代替页面 | **排除**：Bridge 只管文件传输与握手，没有登录/生成/资产接口，见 [STUDIO-CHANNEL.md](STUDIO-CHANNEL.md) |

另一条：`StudioBrowserTransport._evaluate()` 要求**同 host 的 page target 恰好一个**（`len(pages)!=1` 抛「需要唯一的 … 调试页面」），`open_studio_session()` 遇到多页面也返回 `studio_page_not_unique`。所以必须是**一个实例 + 一个官网标签页**，绝不能「每个任务新开窗口/标签」。

---

## 二、现状：哪些地方会显示前端（截至 0.6.2）

| 位置 | 触发 | 现状 |
|---|---|---|
| `ui/studio_session.py` 「登录 / 打开 Studio」 | `session.open` | `studio_session_bootstrap.open_studio_session()` 用 `subprocess.Popen` + `--new-window` 起独立 Edge，**窗口创建即被系统激活并占任务栏** |
| 9 个「官网工具」入口 + 「在工作台打开选中资产」 | `session.workspace` → `focus_workspace()` | 借官网 Nuxt router 跳转后，无条件执行 `Page.bringToFront` **强制置前** |
| 「连接 3ds Max」 | `session.bridge_connect` | 官网 `window.open('about:blank')` 新建 264×606 顶层窗口，**默认置前且占任务栏** |
| `ui/studio.py:57`、`upstream_bridge/ui/panel.py:616`、`ui/studio_web.py:352` | 「打开 Studio」等入口 | `QDesktopServices.openUrl` 唤起系统默认浏览器，**绕过会话**，会额外多出一个浏览器窗口 |
| `ui/studio_web.py` 的 `StudioWebWidget` | 内嵌 `QWebEngineView` | 遗留组件，当前 `panel.py` **未挂载**；项目已定「原生 UI、不内嵌官网」，不再作为显示通道 |

两个容易记错、这里明确纠正的事实：

- 深色小窗口是官网 `about:blank` 的 **Bridge 控制台**（`hasOpener=true`，DOM 由主页面注入），**不是 DevTools**；按 F12 弹出的调试前端才是 DevTools，且不承载连接。见 [STUDIO-BRIDGE-CONNECT.md](STUDIO-BRIDGE-CONNECT.md)。
- **目前没有任何代码回收 Edge**。`open_studio_session()` 里的 `Popen` 句柄只在错误分支用 `process.poll()` 检查一次，不保存；UI 侧 `studio_session.py` 的 `_shutdown_worker()` 只 `kill()` 自己的 `QProcess`（外部会话 worker）。worker 结束后 Edge 继续常驻。窗口隐藏后用户更找不到它，**进程回收必须一并解决**。

还有一点要澄清：现有 `session.open` / `session.workspace` 的调用点本来就属于「登录 / 用户主动打开」白名单，`Page.bringToFront` 在这些场景是需要的。真正的问题是：**会话一启动就占着桌面和任务栏，且用完没有任何「收回后台」的动作**；后台任务（刷新、生成、导出轮询、下载、连接 Bridge）期间窗口一直挂在那里。

会话 profile 现在落在 `tempfile.gettempdir()/TripoMaxAI-Edge-Studio-CDP-9223`，属临时目录；系统清理会丢登录态，不适合长期后台常驻。

---

## 三、参考实现：`xiaoe-course-automation` 的后台浏览器

技能文档在 `~/.workbuddy/skills/xiaoe-course-automation/SKILL.md`，配套工具链源码在 `C:\Users\JDWuX\WorkBuddy\2026-09-11-19-27-42\course_creator_generic\`。它的「后台浏览器」是**有头登录一次 → 登录态导成文件 → 每个任务起一个一次性无头浏览器**。

| 步骤 | 代码 | 做法 |
|---|---|---|
| ① 有头登录一次 | `main.py:72-113` | `pw.chromium.launch(headless=False)` + 空 context；等人扫码/选店，循环等到离开 `/login`（600 s 超时），`ctx.storage_state(path=...)` 导出 `login_state.json` |
| ② 后台每任务自起无头 | `matcat.py:71`、`replay.py:282-285` | `launch(headless=True)` + `new_context(storage_state=str(STATE))`；跑完 `close()`，桌面与任务栏零残留 |
| ③ 业务请求在页面上下文里发 | `replay.py:84-108` | `page.evaluate` 执行同源 `fetch(..., credentials:'include')` —— 与本项目的 `app.$request(...)` 同套路 |
| ④ 登录态失效显式报错 | `replay.py:111-118` | 命中 `/login` / `chooseshop` 抛 `BLOCKED_LOGIN_REQUIRED`，提示重跑 `--save-login`，**不自动重试** |

显示开关也很直白：`server.py:366` 的 `--no-browser`（本地操作台不自动弹浏览器）；`danmaku.py:79` 是唯一 `headless=False` 的例外，因为要真实 iframe / DOM 交互，其余几十个脚本全是 `headless=True` —— 对应第六节的显示白名单。

它踩过的坑：

- 登录态文件必须**相对 `--config-dir` 解析**（`config_loader.py:80-83`）；按 CWD 解析曾导致 `storage_state` 被静默丢弃、打开就跳登录页且不报错（`pitfalls.md` §1085）。
- 登录完成判据别钉死在「URL 含 `course_id`」；用户扫完码常停在店铺首页/多店选择页，旧逻辑白等 10 分钟无报错（`main.py:93-101`）。
- 高频开 context 会被服务端踢登录态 → 单线程串行、不做并发写。
- 强杀跑批后约 15 分钟 WAF 会断连（仅限带登录态的无头浏览器），结论是「等即解，别反复重试」。
- 分享工具链前必须删 `login_state.json`，里面是明文凭证。

### 对照结论（已按最终口径修正）

它印证了「窗口完全不出现」是可达的目标状态；但**它的进程生命周期不适用**：用户要的是同一个浏览器一直在后台、随时能升窗交互，不是每个任务起停一次。因此：

- 可借鉴：显示/不显示的显式开关、失效后显式报错且不自动重试、串行不并发、登录完成判据别钉死 URL。
- **不照搬三处**：① 不导出 `storage_state`（明文凭证），改为持久化 `user-data-dir` profile，插件不碰凭证；② 不引 Playwright（依赖系统 Python 3.12 + `playwright install chromium`，Max 侧不能混装），继续原生 Edge + 原生 CDP；③ 不每任务起停浏览器（会踩 `studio_page_not_unique` 并可能触发风控）。
- **headless 从「主路径」降为备选 B**：因为它做不到「同一个浏览器随时升窗做登录和 3D 交互」——同一 `user-data-dir` 不能两个实例并存，每次切换都要关掉再起，导出轮询会被打断。主路径 A（有头 + 隐藏窗口）升窗只需 `SW_SHOW`，不重启实例，更贴合需求。

---

## 四、主路径 A：有头 Edge 后台常驻 + 窗口隐藏

### 4.1 状态机

```
[插件/会话启动]
   │ Popen 有头 Edge（--new-window + 反节流 flags），CDP 9223 就绪
   │ 按启动 PID 枚举 Chrome_WidgetWin_1 → 逐个 ShowWindow(SW_HIDE)
   ▼
[后台常驻]  窗口不可见、任务栏零残留；官网页面、$request、WebSocket 全部照常运行
   │
   ├─ 登录 / 用户主动打开前端 ──> session.reveal
   │     SW_SHOW + SetForegroundWindow + Page.bringToFront
   │     （登录判据：assets.list 成功，不探测凭证）
   │     用完 ──> session.background 重新 SW_HIDE（手动按钮或超时）
   │
   ├─ 其余所有动作：不发任何显示/激活命令，窗口保持隐藏
   │
   └─ 登录态失效 / 握手失败：显式报错、可升窗排障，不自动重试、不并发重连
[退出] 关闭自己启动的 Edge（或按设置保留后台会话）
```

### 4.2 窗口隐藏的实现要点

- 用 `ctypes` + `user32.EnumWindows` / `GetWindowThreadProcessId`，按**启动 PID** 过滤 `Chrome_WidgetWin_1` 顶层窗口；`ShowWindow(hwnd, SW_HIDE)` 让窗口与任务栏按钮一起消失。已有系统级枚举证据：本机 Edge 主窗口与 264×606 弹窗同属一个 PID（49120），类名均为 `Chrome_WidgetWin_1`，按 PID 批量处理可行。
- **必须覆盖所有顶层窗口，而不只是主窗口**。官网 `window.open('about:blank')` 的 Bridge 控制台会新建一个顶层窗口；若只隐藏主窗口，点「连接 3ds Max」后任务栏会立刻冒出小窗口，破坏「零残留」。做法：后台模式下监控 CDP `/json/list`，发现新的 `about:blank` target 后按 hwnd 隐藏对应窗口；**绝不关闭该窗口** —— 官网在窗口关闭时会断掉 60630 WebSocket（见 [STUDIO-BRIDGE-CONNECT.md](STUDIO-BRIDGE-CONNECT.md)）。
- 升窗时只显示主窗口（以及用户要看的那个页面），不要把所有隐藏窗口一次性 `SW_SHOW`；DevTools 窗口若存在，保持隐藏。
- 用户自己把窗口切到前台时，插件**不强行拉回隐藏**（不打扰）；只在动作开始时确保不触发显示命令。
- 隐藏 ≠ headless：WebGL、canvas、DOM、定时器都在真实有头渲染进程里，升窗后可直接交互，不需要重建页面。

### 4.3 反后台节流是硬要求

窗口隐藏 / 页面不可见后，Chromium 会把定时器节流到分钟级、把渲染器降为后台。官网 Bridge 心跳 5 s、`pongTimeout` 10 s，节流会直接心跳超时掉线；导出轮询 8 s 也可能被拖慢。启动参数必须加：

```text
--disable-background-timer-throttling
--disable-backgrounding-occluded-windows
--disable-renderer-backgrounding
--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling
```

### 4.4 逐项改动点（设计，未实施）

| 项 | 现状 → 目标 |
|---|---|
| 启动参数 | `studio_session_bootstrap.open_studio_session()` 的 `Popen` 列表加上述 4 个反节流 flags；保留 `--new-window` 与唯一落地页 `/workspace/generate` |
| 窗口管理 | 新增 Win32 窗口管理器（按 PID 枚举 + `SW_HIDE` / `SW_SHOW` / `SetForegroundWindow`）；保存启动 PID 与所有已隐藏 hwnd |
| 启动后收后台 | CDP 就绪后立刻 `background()`，把焦点还给 Max；**登录按钮**走 `session.login` = 启动 + 立即 `reveal()` |
| 置前行为 | `studio_worker.focus_workspace()` 里 `Page.bringToFront` 改为按 `reveal` 参数**条件执行**；后台导航只做 `$router.push` |
| 命令协议 | `session.open` 增加 `reveal` 参数（登录 true / 后台保活 false）；`session.workspace` 增加 `reveal`（9 个官网工具 + 在工作台打开选中资产 = true；仅为取 ID 的后台路由 = false）；新增 `session.reveal` / `session.background` / `session.close_browser` |
| Bridge 弹窗 | `session.bridge_connect` 后把新出现的 `about:blank` 顶层窗口隐藏；`bridge_popup_present()` 仍读 CDP `/json/list`，不依赖窗口可见性 |
| 绕过入口 | 三处 `QDesktopServices.openUrl(https://studio...)` 统一收口到会话命令，避免后台模式下又弹出一个系统浏览器 |
| 会话 profile | `tempfile.gettempdir()/...` → `data_root/studio_browser_profile`（持久化）。**一个 profile 即可**：Cookie 按 host 天然隔离，`studio.tripo3d.com` 与 `studio.tripo3d.ai` 的登录态互不串号；拆成两个 profile 反而会导致切区各登录一次，且两个 Edge 实例不能并存 |
| 进程回收 | 保存 `Popen` 句柄 / PID；`session.close_browser`、worker 退出、Max 崩溃路径都要关掉自己启动的 Edge；设置项「退出后保留后台会话」默认关闭 |
| 安全边界 | `_evaluate()` 唯一 page target 约束、固定 JS / 固定 action 白名单、不读凭证、不暴露任意 JS 入口，全部保持不变 |
| 实施开关 | 建议 `studioSessionBackgroundMode`，默认 `off`（保持 0.6.2 现状）；本轮**不实现该开关、不写任何功能代码** |

### 备选 B：真 headless（不采用，仅记录）

`--headless=new` + 同 profile + 9223 CDP 常驻，任务栏天然零残留。但登录必须另起一个可见实例、同 profile 不能并存，每次切换都要关掉再起、重启会话并打断轮询；且 headless 下 `window.open` 是否生成 CDP target、WebGL 能否渲染、风控是否拦截都未验证。**只有当 A 的隐藏方案在实测中过不去时才评估**，届时重新走一遍第七节门槛。

---

## 五、显示白名单与后台动作清单

### 必须显示前端（唯一允许升窗的场景）

| 类别 | 为什么必须可见 | 现有 / 计划入口 |
|---|---|---|
| 登录、验证码、二次验证、切换账号 | 真人操作与风控交互 | 「登录 / 打开 Studio」→ `session.login` |
| Studio 工作台的**交互式制作** | 依赖视觉判断与 canvas 笔刷，无法用参数表达：3D 视口、部件拆分/补全选区、画笔局部重绘、贴图编辑、绑定动画预览、多视图摆放 | 9 个「官网工具」→ `session.workspace(reveal=True)` |
| 「在工作台打开选中资产」 | 用户主动要求看官网页面 | 同上 |
| 额度 / 订阅 / 计费确认页 | 需用户知情确认 | 官网页面 |
| 故障排障 | 登录态失效、官网改版、资源加载失败、Bridge 握手失败时需看页面 | `session.diagnose` 失败后手动 `session.reveal` |
| 官网 A 路人工挑模型 | 需肉眼选卡片 | 默认**不启用**；插件已用 B 路本地入队，见 [STUDIO-EXPORT-TO-MAX.md](STUDIO-EXPORT-TO-MAX.md) |

### 一律后台、窗口保持隐藏

代理启动与健康检查、CDP 保活与诊断、`assets.list` / 筛选 / 翻页、`project.history`、`task.get`、`asset.export_limits`、文生模型提交与查询、FBX 导出创建 / 轮询、下载与 ZIP/FBX 文件头校验、`BridgeAdapter.import_local_result()` → importer 队列 → `ModelImporter` / `rt.importFile()`、`session.current_asset`（只读 URL）、`session.bridge_connect`（点官网开关 + 隐藏新弹窗）、纯 URL 路由跳转（仅为给 `current_asset` 取 ID 时不升窗）。

---

## 六、会话丢失与登录窗口误关的恢复

**先厘清发生时机**：窗口隐藏后用户根本无从「不小心关闭网页」，误关只可能发生在两个**显示窗口期** —— 登录、用户主动打开官网工具。隐藏期要防的是另一类：Edge 自己崩溃、被任务管理器结束、系统清理 profile、或登录态过期。

### 6.1 现有代码已有的自愈能力（不必重做）

| 代码 | 行为 |
|---|---|
| `open_studio_session()` | 先 `probe_cdp(9223)`；CDP 就绪且同 host 页面数为 0 时，`new_studio_page()` 用 `PUT /json/new?<落地页>` **重建唯一官网页面** |
| 同上 | CDP 不通且 `port_is_free(9223)` 为真时，重新 `Popen` 起**同 `--user-data-dir`** 的 Edge；端口被占则返回 `cdp_port_busy`，不抢端口、不杀进程 |
| `diagnose()` | 已返回 `studioPageCount` 与 `portFree`，正好是判定数据 |
| `ui/studio_session.py` | `_session_ready` 只在 `assets.list` 成功（`_render()`）置 True；`session.open` 返回 `opened_login_manually` 时置 False。重建后必须重新点「连接 / 刷新」确认，**不会因页面回来就误判已登录** |
| 凭证 | 登录态留在浏览器自己的 profile 里，插件不读、不复制 Cookie / Token |

也就是说：**单纯「关掉标签页」或「关掉整个 Edge」，下一次会话命令本来就能把页面/进程拉回来**。真正的问题在下面。

#### 6.1.1 为什么通常「不用重新登录」——是 profile，不是历史记录

常见误解：把「浏览器历史记录」当成保存登录的东西。历史记录（`History`）只是一份访问过的 URL 清单，**不含任何凭证**；删掉历史记录不会掉登录，清空 Cookie / 站点数据才会。真正让「重开官网仍免登录」的是 `--user-data-dir` 指向的那个 profile 目录里的 **Cookies、Local Storage、IndexedDB**，加上服务端 session 尚未过期。`open_studio_session()` 没有 `--incognito`、没有禁用持久化，所以这些数据一直落盘；`new_studio_page()` 用 `PUT /json/new` 在**同一个 Edge 进程 / 同一个 profile** 里开新标签页，天然带上同一份 Cookie；整个 Edge 退出后用同一 `--user-data-dir` 重新 `Popen`，登录态同样还在。因此 6.3 的两条恢复分支**默认都免登录**，不需要用户再输一次账号。

两个必须说清的边界：

- **插件用的是专用 profile，不共享日常 Edge 的登录态**。用户平时在自己浏览器里登着 Tripo，插件这个后台 Edge 仍是未登录，第一次必须单独登录一次；这是刻意隔离，插件不读取日常浏览器的其它站点数据。
- **免登录 ≠ Bridge 自动恢复**。页面重建后 Vue 应用是新的，60630 WebSocket 已断，仍要重新点「连接 3ds Max」；`_session_ready` 也必须重新 `assets.list` 确认，不沿用旧值。

即使 profile 完好，下列情况仍会要求重新登录：服务端 session / refresh token 到期、官网主动登出或改密码、风控踢下线、Cookie 被清理（「关闭时清除 Cookie」策略、清理站点数据、Edge 升级）、profile 被系统清理或损坏、第三方授权回调中断。当前 profile 落在 `%TEMP%`，最容易被触发，这正是 6.6 把持久化列为前提的原因。

### 6.2 隐藏窗口后暴露的新问题

1. **发现不了**。现有代码没有 `Target.targetDestroyed` 订阅，也没有定时探测；用户看不见窗口，往往要等下次操作报 `session_unavailable` / `studio_page_not_unique` 才知道会话早没了。
2. **重建会突然弹到前台**。`/json/new` 与 `Popen` 默认创建可见窗口，后台模式下必须重建后立刻 `SW_HIDE`；登录窗口期恰恰相反，必须保持显示。
3. **Bridge 会连带断**。主页面销毁 → Vue 应用销毁 → 60630 WebSocket 关闭 → Max 面板回到「等待连接」。插件不能自造 WS 客户端（单客户端规则），只能提示用户重点「连接 3ds Max」；现有 `connect_bridge()` 的 `already_on` / `switched_on` / `recreated` 状态机可幂等重建，见 [STUDIO-BRIDGE-CONNECT.md](STUDIO-BRIDGE-CONNECT.md)。
4. **登录态可能真丢，但不是因为「关了窗口」**。关窗口本身不清 Cookie（见 6.1.1）；真正的风险是 profile 在 `%TEMP%` 被系统清理、服务端 session 到期、官网风控登出，或验证码 / 第三方授权流程被中断，这些才需要重新发起登录。

### 6.3 恢复状态机（设计）

- 增加 `login_pending` 标志：登录窗口期**不隐藏、不自动收窗、不超时隐藏**；`assets.list` 成功或用户取消后清除。
- 增加轻量看门狗：Qt `QTimer` 每 2–3 s 读 `probe_cdp` + `/json/list`（或订阅 CDP `Target.targetDestroyed`），只在状态变化时触发；不发业务请求、不做高频轮询。

| 关了什么 / 状态 | 判据 | 恢复动作 |
|---|---|---|
| 只关了标签页，Edge 还在 | CDP ready，`studioPageCount=0` | `/json/new` 重建**唯一**落地页；登录期 → 重新显示窗口 + 状态栏提示；后台期 → 静默重建 + 立刻 `SW_HIDE` |
| 关了整个窗口 / 进程退出 | CDP unreachable，`portFree=true` | 等 profile 锁释放 → 重新 `Popen` 同 profile + 4 个反节流 flags → 按 `login_pending` 决定显示/隐藏 |
| 9223 被别的进程占用 | CDP unreachable，`portFree=false` | 不抢端口、不杀进程，报 `cdp_port_busy`，提示用插件里的「重新打开登录窗口」 |
| 同 host 页面 >1 | `studio_page_not_unique` | 不自动删标签（可能是用户手动开的），提示只保留一个 |
| 登录流程被中断 | `login_pending=True` 且页面消失 | 重建并**重新显示**窗口，提示「登录窗口被关闭，已重新打开；登录态保留则继续，否则重新登录」；授权回调中断则提示重新发起，**不自动重试** |

任何恢复完成后：重新 `assets.list` 确认登录态，不沿用旧 `_session_ready`；并提示「3ds Max Bridge 连接可能已断开，请重新点连接」。

#### 6.3.1 场景：登录完成后顺手关掉了浏览器

这是用户最担心的一条，先给结论：**关掉浏览器不等于会话报废**。登录完成的判据是 `assets.list` 成功，此时 `login_pending` 已清除、Cookie 已写进 profile；进程随后消失，凭证仍在盘上（见 6.1.1）。

后台模式下要求做到「用户无感」：

1. 看门狗在 2–3 s 内发现 CDP unreachable 且 `portFree=true`，**不依赖用户下一次点击**；
2. 等 `SingletonLock` / profile 锁释放（Edge 退出常残留子进程），再用**同一 `--user-data-dir`** + 4 个反节流 flags 自动 `Popen`；
3. 新窗口一出现立刻 `SW_HIDE`，不让它弹到前台或任务栏；
4. 自动跑一次只读 `assets.list` 验证登录态：成功 → 状态回「后台运行中」，**用户什么都不用做，也不需要重新登录**；失败（401 / 跳登录页）→ 才升窗并提示「登录态已失效，请重新登录」；
5. 提示 Bridge 可能已断开，请重点「连接 3ds Max」；插件不自动重连 60630。

三条边界：

- **正在跑的生成 / 导出会被打断**。轮询返回 `session_unavailable` 后把任务标为 `interrupted`，**绝不自动重跑付费动作**（`submission_unknown` 不重试规则不变），提示用户到 Studio 核对任务结果后再决定是否重新发起。
- **防止崩溃循环**。自动重启设上限（如 5 分钟内最多 3 次）与退避，连续失败就停在「浏览器已退出」状态并给出手动「重新打开登录窗口」按钮，不要无限拉起进程。
- **区分「用户关掉」与「插件退出时自己关掉」**：后者是正常收尾，用 `shutting_down` 标志拦住，不应触发自动重启。

现状（0.6.2）**还没有这层自动恢复**：进程没了只能等用户下一次点会话命令才重建，重建出来的窗口也是可见的。所以本节是后台模式必须新增的能力，不是已有行为。

### 6.4 故障必须在插件面板可见

窗口看不见，状态就得搬到 UI 上。建议一个状态位 + 一个按钮：

- 状态：`后台运行中` / `页面已丢失，正在恢复` / `浏览器已退出，正在按原 profile 恢复（通常免登录）` / `登录态已失效，请重新登录` / `调试端口被占用`；只有 `assets.list` 失败才允许进入「请重新登录」，别把「窗口被关」误报成「要重新登录」；
- 按钮：「重新打开登录窗口」（复用 `session.login`），失败时给出具体原因；
- 用状态栏 / 轻提示，**不要模态弹窗打断操作**；`session.diagnose` 保留为手动诊断入口。

### 6.5 绝对不做

- 不因为窗口被关就自动重跑生成 / 导出（可能重复扣费）；`submission_unknown` 不重试的规则不变；
- 不读取 / 复制 Cookie、Token、`storage_state` 来「恢复登录」，登录态只靠浏览器自己的 profile；
- 不杀掉占用 9223 的其他进程，不自动删除多余标签页；
- 不在 `login_pending` 期间自动隐藏窗口，不在恢复过程中静默吞掉错误；
- 不新建第二个官网标签页而触发 `studio_page_not_unique`。

### 6.6 这让 profile 持久化从「建议」变成「前提」

`%TEMP%/TripoMaxAI-Edge-Studio-CDP-9223` 一旦被系统清理，误关就等于必须重新登录。所以第 4.4 节的 `data_root/studio_browser_profile` 要先做，恢复链路才有意义。保持**单一 profile**：Cookie 按 host 隔离，cn/ov 不会串号，两个区域的登录态可以并存；若为了物理隔离拆成两份 profile，就要接受「切区必须重新登录」这一代价。

---

## 七、实施后仍须真机验证的门槛（代码已接线，运行时未验收）

1. `SW_HIDE` 对 Edge 主窗口 + `about:blank` 弹窗 + DevTools 逐个生效后，**任务栏 / 程序坞是否真的零残留**（含运行中新弹窗）。
2. 隐藏期间 Bridge 5 s 心跳是否稳定，4 个反节流 flags 是否足够；`document.visibilityState` / occlusion 是否触发官网风控或限速。
3. 隐藏期间 `Runtime.evaluate` / `$request` / 8 s 导出轮询是否被节流或冻结。
4. 隐藏窗口的 WebGL / canvas 是否保留上下文，升窗后 3D 视口能否直接交互而不必刷新页面。
5. `SW_SHOW` + `SetForegroundWindow` 与 `Page.bringToFront` 的调用顺序，会不会出现窗口闪一下又消失、或焦点抢不回来。
6. `window.open` 新弹窗能否被及时捕获并隐藏，且隐藏动作本身不会触发官网的「窗口关闭 → 断开 WebSocket」逻辑。
7. 登录完成判据（`assets.list` 成功）在隐藏/升窗切换时是否稳定，不会反复弹登录页。
8. profile 迁到 `data_root` 后重启会话登录态是否保留；清空 History 但保留 Cookie 是否仍免登录、清空站点 Cookie 是否确实要求重新登录；cn/ov 两个 host 的登录态在同一 profile 下是否并存且不串号。
9. 会话进程被 `kill()`、Max 崩溃、插件卸载时，隐藏的 Edge 能否被可靠回收，不留孤儿进程。
10. 国际区 `ov` 在隐藏窗口下经插件代理的只读动作是否仍正常（`session.status` / `diagnose` / `open` / `workspace` / `assets.list`）。
11. 看门狗能否稳定区分「标签页关闭 / 进程退出 / 端口被占」三种状态，且不误触发重建或重建出第二个官网标签页。
12. `/json/new` / 重新 `Popen` 之后，新窗口能否在用户察觉前完成 `SW_HIDE`；登录期反之能否保持显示而不被自动收走。
13. Edge 刚退出就重起时 profile 锁是否释放干净；第三方授权中断后重新发起登录是否可行。
14. 「登录完成后主动关闭整个 Edge」的全链路：看门狗自动重建 → 新窗口立刻 `SW_HIDE` → `assets.list` 免登录验证 → 中断中的生成 / 导出不重跑 → Bridge 提示重连；以及连续崩溃时重启上限是否生效。
15. 后台 Edge 与用户日常 Edge 同时运行时，两个 `--user-data-dir` 是否真的互不干扰（登录态、扩展、默认浏览器提示、文件锁）。
16. Max 进程已注入 `HTTP_PROXY` / `HTTPS_PROXY` / `NO_PROXY` 时，`Popen` 启动的后台 Edge 是否受影响；改为传显式 `env` 后，CDP 本地请求与页面 `$request` 是否仍正常。
17. 长时间后台常驻的内存 / CPU / GPU 占用是否可接受；Max 退出、插件卸载后进程回收是否彻底，不留孤儿进程。

代码已按这些门槛接线，但**以上任一在真机不通过时，就把对应功能留在显示白名单、或关闭 `studioSessionBackgroundMode` 退回可见模式**，不得靠猜继续开启。

---

## 八、对用户日常浏览器的影响与隔离边界

结论：**不会改动日常浏览器**。后台会话是一个独立的 Edge 实例，碰不到用户平时那个 profile、设置或系统代理；真正有感知的只有「多一组进程占资源」和「9223 端口被占」。

### 8.1 隔离依据（除窗口行为外均为 0.6.2 代码事实）

| 项 | 依据 | 对日常浏览器 |
|---|---|---|
| 浏览器数据 | `open_studio_session()` 的 `Popen` 用独立 `--user-data-dir=<专用 profile>` | Cookie / 历史 / 书签 / 密码 / 扩展 / 下载 / 设置完全不共享；日常 Edge 里登录的 Tripo 不会被插件读到，插件里的登录也不会写进日常 Edge |
| 默认浏览器 | `--no-default-browser-check` + `--no-first-run`，不改注册表关联 | 系统默认浏览器不变，也不会弹「设为默认」提示 |
| 系统代理 | `proxy_runtime.py` 只注入**当前 Max 进程**的 `os.environ`（`HTTP_PROXY` 等）与全局 opener，明写「不改系统代理 / 注册表」，退出时逐字还原并保留用户原有 `NO_PROXY` 白名单 | 日常浏览器的代理设置、系统代理开关一律不变 |
| CDP 端口 | 端口被占时返回 `cdp_port_busy`，不抢端口、不杀进程 | 不会杀掉用户自己的调试浏览器 |
| 窗口与焦点 | **后台模式目标，现状仍会 `Page.bringToFront` 置前**：后台期不发显示 / 激活命令，窗口 `SW_HIDE` | 任务栏不出现第二个 Edge 按钮，不抢焦点、不打断正在输入 |

### 8.2 真实存在的影响（必须如实说明）

1. **多一组 `msedge.exe` 常驻**。官网页面有 WebGL、Bridge 5 s 心跳、导出 8 s 轮询，隐藏不等于休眠，会持续占内存 / CPU / GPU 与少量带宽。这是唯一持续的代价，用「退出后保留后台会话」设置（默认关）给用户选择。
2. **9223 端口被占用期间**，用户自己想用同端口做 CDP 调试会失败；反过来若用户先占了 9223，插件报 `cdp_port_busy` 并拒绝启动，不会强抢。
3. **Max 退出后可能留孤儿进程**。现状 `Popen` 句柄不保存、UI 只结束自己的 worker 进程，隐藏的 Edge 不会随 Max 退出 —— 这是 4.4 / 6.3.1 必须补的进程回收，否则「看不见却一直在跑」。
4. **三处 `QDesktopServices.openUrl`**（`ui/studio.py:57`、`upstream_bridge/ui/panel.py:616`、`ui/studio_web.py:352`）会在用户主动点「打开 Studio / 教程」时唤起**系统默认浏览器**，额外多开一个窗口；后台模式要收口到会话，避免绕过隐藏实例（其中 `studio_web.py` 是未挂载的遗留组件）。
5. **环境变量继承是唯一待验证的交叉点**。后台 Edge 由 Max 进程 `Popen` 启动且未指定 `env=`，会继承该进程已注入的 `HTTP_PROXY` / `HTTPS_PROXY` / `NO_PROXY`。Windows 版 Chromium 主要读系统代理设置，但继承后的实际行为未实测；这**只影响这个后台实例**，日常 Edge 的父进程不是 Max，不继承这些变量。若要彻底隔离，给 `Popen` 传一份显式 `env`（保留 `NO_PROXY` 回环白名单，避免 CDP 本地请求被塞进代理）。

### 8.3 不受影响的日常操作

开关 / 更新 / 重启日常 Edge、清理日常浏览器的历史与 Cookie、切换默认浏览器、关闭所有可见 Edge 窗口，都不会破坏后台会话；后台窗口也不会出现在这些操作里，任务管理器里看到两组 Edge 进程属正常。唯一例外：用户手动结束**所有** `msedge.exe`、系统清理 `%TEMP%` 下的 profile、或注销 / 重启系统，会触发 6.3.1 的恢复链路。

### 8.4 换成 Google Chrome 能否解决这些问题

先厘清一个常见误解：**插件的后台 Edge 与用户日常 Edge 本来就是两个独立进程、两套 profile**，靠的是 `--user-data-dir`，不是靠浏览器品牌。「两个都是 Edge 所以会互相干扰」并不成立。

| 前面列出的问题 | 换 Chrome 的结果 |
|---|---|
| 窗口隐藏 / 任务栏零残留 | **不变**：Chrome 同为 Chromium，窗口类仍是 `Chrome_WidgetWin_1`，照样要按 PID 逐个 `SW_HIDE` |
| 隐藏后定时器节流 / Bridge 5 s 心跳 | **不变**：同一套 Chromium 后台节流策略，4 个反节流 flags 一个都不能少 |
| profile / 登录态隔离 | **不变**：`--user-data-dir` 是通用参数；但换过去要**重新登录一次**，Edge profile 里的 Cookie 不会迁移 |
| 系统代理 / 环境变量继承 | **不变**：注入的是 Max 进程的 `os.environ`，与浏览器品牌无关 |
| 9223 端口冲突 | **不变** |
| Max 退出留孤儿进程 | **不变**：这是 `Popen` 句柄没保存的代码缺陷，换品牌不会自己修好 |
| `QDesktopServices.openUrl` 弹系统默认浏览器 | **不变**；若 Chrome 恰是系统默认，反而更容易和后台实例混淆 |
| Bridge `window.open('about:blank')` / 60630 | **不变**：CDP 协议、`PUT /json/new`、`Page.bringToFront` 全部通用 |
| 与日常浏览器混淆、手动结束进程时误杀 | ✅ **唯一实质改善**：`chrome.exe` 与 `msedge.exe` 一眼可分（前提是你日常用 Edge） |

**换 Chrome 新增的代价**

1. **丢掉零安装依赖**。Edge 是 Windows 10/11 自带；Chrome 需用户自行安装，分发包无法保证目标机器有，国内 / 企业环境尤其明显。
2. **代码与实测证据要重做**。`studio_session_bootstrap.edge_executable()` 硬编码 `Microsoft/Edge/Application/msedge.exe`（Chrome 还要补 `%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe` 这类用户级安装路径）；`tests/test_studio_startup.py` 两处 patch、`ui/studio_session.py` 与 `ui/help.py` 的「独立 Edge」文案、`RUNNING.md` 与多份 docs、`verification/*.json` 里的 `msedge.exe` 窗口与进程证据都要改或重采。**官网协议证据、Bridge 连接、落地路径、导出链路的实测结论全部基于 Edge，换 Chrome 后必须整批重跑**，不能沿用。
3. **Chrome 特有的一项限制**：Chrome 136 起 `--remote-debugging-port` / `--remote-debugging-pipe` 不再对默认数据目录生效，必须搭配非默认 `--user-data-dir`（Chrome 官方 2025-03「remote-debugging-port 安全变更」，developer.chrome.com/blog/remote-debugging-port）。本项目本来就用了独立 profile，**恰好符合**，不会踩；但实机验收仍要确认。
4. **必须重新登录一次**。Edge profile 的登录态不会迁移；Chrome 的 App-Bound Encryption 让跨 profile 复制凭证更不可行 —— 本项目本来就不读凭证，无影响，但也断了「复用日常登录」这条路。

**结论**：换 Chrome 解决不了前面任何一条技术问题，只改善「进程可辨识性」；真正的问题（窗口隐藏、自动恢复、进程回收、env 隔离）全在插件代码里，与浏览器品牌无关。更划算的做法是保持 Edge 作为默认（自带、零安装），在面板里把「后台会话」做成可见状态位 + 「退出后台会话」按钮来消除混淆；如确有需要，再提供可选的 `studioBrowserExecutable` 配置允许高级用户指向 Chrome。**本轮不实施该配置**；若日后要做，第七节的 17 条门槛需在新浏览器下整批重跑，尤其是窗口枚举、Bridge 弹窗与心跳节流三项。

---

## 九、实施状态与后续（2026-11-13）

**已实施，作为 0.6.2 的可选功能，开关默认关闭。** 关闭时行为与原来的 0.6.2 完全一致：不隐藏窗口、不写状态文件、不启动看门狗、不回收 Edge、不传反节流参数。

### 9.1 改动文件

| 文件 | 内容 |
|---|---|
| `src/tripo_max_ai/studio_window_manager.py`（新增） | Win32 `EnumWindows` / `ShowWindow` / `PostMessage` / `OpenProcess` 封装；按记录 PID 过滤 `Chrome_WidgetWin_1`；显隐、只读枚举、优雅关闭与「仅终止 msedge.exe」校验；非 Windows 安全降级 |
| `src/tripo_max_ai/studio_background.py`（新增） | 状态文件（仅 PID / 端口 / 区域 / 标志）、状态分类、看门狗线程、页面/进程恢复、5 分钟 3 次重启上限、显隐与回收 |
| `src/tripo_max_ai/studio_session_bootstrap.py` | 4 个反节流 flags、`data_root/studio_browser_profile` 持久化、保存 PID 与 Popen 句柄、启动后按 `reveal` 显隐、新增显隐/状态/回收接口；旧签名全部保留 |
| `src/tripo_max_ai/studio_worker.py` | `Page.bringToFront` 改条件执行；新增 `session.login` / `attach` / `reveal` / `background` / `background_status` / `close_browser`；`session.workspace` 支持 `reveal`；Bridge 弹窗自动隐藏；`--background-mode` 启动看门狗线程 |
| `src/tripo_max_ai/ui/studio_session.py` | 「会话设置」新增两个开关；面板可见状态位 + 显示 / 收回 / 重新登录 / 退出后台会话四个按钮；看门狗事件分流；`assets.list` 成功后自动收回；`dispose()` 本地回收 |
| `src/tripo_max_ai/ui/studio_url_router.py`（新增） | 后台模式下把三处 `QDesktopServices.openUrl` 官网入口改道到会话；开关关闭时保持原行为 |
| `ui/studio.py`、`ui/studio_web.py`、`upstream_bridge/ui/panel.py`、`ui/help.py` | 入口收口与帮助文案 |
| `scripts/verify_background_session.py`（新增） | 离线自检查（72 项） |
| `verification/background-session-static-0.6.2.json`（新增） | 静态验证记录；`PROJECT.json`、`RUNNING.md`、`build_bundle.py` 同步 |

### 9.2 开关与命令

- `studioSessionBackgroundMode`（默认 `false`）、`studioSessionKeepBrowser`（默认 `false`），均为 `QSettings('TripoMaxAI','Workspace')` 项。
- 新增命令：`session.login`（显示）、`session.attach`（隐藏启动）、`session.reveal`、`session.background`、`session.background_status`、`session.close_browser`。**原有 `session.status` 语义保持不变**（仍走页面 `$request`），后台状态另起命令名。
- 看门狗事件 `{'event':'background_state',...}` 不占用业务命令通道，UI 只更新状态位；`needsRevalidate` 时清空 `_session_ready` 并提示重新「连接 / 刷新」与重连 Bridge。

### 9.3 实现要点

- 隐藏的是**有头 Edge 的所有顶层窗口**，不是 headless；登录/主动打开时只显示主窗口，Bridge 小窗口保持隐藏但绝不关闭。
- profile 迁到 `data_root/studio_browser_profile`；**未给 `Popen` 传显式 `env`**（8.2 第 5 条仍待实测，避免破坏国际区代理）。
- 自动恢复只重建浏览器与页面，**绝不自动重跑生成 / 导出**；`submission_unknown` 不重试规则不变。
- `close_browser` / 显隐前校验 PID 映像名必须是 `msedge.exe`，防止 PID 复用误伤其它进程窗口。
- 退出插件时 UI 直接本地回收（不依赖 worker 存活）；**Max 硬崩溃无法保证**，已列入验收门槛。

### 9.4 验证结果

- 离线自检查 `scripts/verify_background_session.py`：**72 项 / 0 错误**。所有 websocket / CDP / Popen 边界均 mock，窗口调用一律用 `pid=0`，没有显示、隐藏或关闭任何真实窗口。
- 既有启动回归 `tests/test_studio_startup.py`：**9 项全部通过**，证明默认路径向后兼容。
- 项目静态校验与交付包完整性校验见 [静态验证记录](../verification/background-session-static-0.6.2.json)。
- 既有静态 / 只读证据仍以 [导出到 Max 记录](../verification/export-to-max-readonly-0.6.2.json)、[Bridge 连接记录](../verification/bridge-connect-readonly-0.6.2.json)、[落地路径记录](../verification/studio-landing-paths-0.6.2.json) 为准。
- **没有启动浏览器、没有连接 60630、没有提交付费任务、没有修改 Max 场景。**

### 9.5 仍需真机验收

第七节 17 条门槛**全部仍需在 3ds Max 中实测**，代码只是把机制接好。最关键：隐藏后 Bridge 5 s 心跳与 8 s 导出轮询、`window.open('about:blank')` 新窗口能否被及时隐藏且不断 60630 WebSocket、升窗后 WebGL 视口、profile 锁释放时序，以及 Max 硬崩溃时的进程回收。真实导出下载、`rt.importFile()` 结果、Qt 弹窗时序仍是整个项目未完成的验收项。

建议验收顺序：保持开关关闭确认旧行为 → 真机开开关 → 登录 → 「连接 / 刷新」→ 观察窗口与任务栏零残留 → 点「连接 3ds Max」确认 Bridge 仍连上且小窗口不出现 → 手动关闭 Edge 观察自动恢复 → 最后再做一次真实导出。所有改动仍未 `git commit`。
