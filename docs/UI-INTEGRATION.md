# 三层集成设计：自建前端 / auroraview 容器 / Studio 数据层

状态：**设计稿 v1（2026-11-14）**。依据 R1 探针 P0–P6 的真机结论（[BRANCH-ROUTES.md](BRANCH-ROUTES.md) 第 3 节），定义正式集成的分层、协议、端口与分期。**本文不含实施代码**；P5（重启保留等）随实施一起验收。

前置裁定：UI 必须自建可 DIY（用户，2026-11-14）；数据层只保留 R5 Studio 会话（R4 官方 API 已出局）；容器只保留 R1（auroraview 停靠，P2 通过）。

---

## 1. 目标与非目标

**目标**

1. 自建 Web 前端停靠进 3ds Max，样式与交互完全自主，改 UI 不碰数据层。
2. UI 迭代与 Studio 官网改版彻底解耦：官网改版只影响数据层的页面脚本。
3. 复用已验收资产：Studio 无头会话（`studio_browser_transport`）、Bridge 60630 导入链、账号设置、代理运行时。
4. 现有原生 Qt 面板保留为可切换兜底，直到 Web 面板通过 P5。

**非目标**

- 不嵌 Studio 页面（违背 UI 自建）；不引入官方 API v3（已裁定）。
- 不在本期改 Studio 页面内 `$request` 的语义与登录流程（登录仍按 [PLUGIN-LOGIN-DESIGN.md](PLUGIN-LOGIN-DESIGN.md)）。
- 不把 60630 扩成通用脚本通道；不新增第二个与 Studio 争单连接的 WS 客户端。

---

## 2. 架构总览

```text
┌─ 3ds Max 2024 进程 ──────────────────────────────────────────────┐
│ 主线程（Qt 事件循环 / pymxs / 场景写事务）                        │
│                                                                  │
│  ┌ QDockWidget  objectName=TripoMaxAI_Dock ───────────────────┐  │
│  │  Qt 容器（contentsMargins=8px，P6 定案）                    │  │
│  │    └── WebView2（auroraview QtWebView）                     │  │
│  │          └── 自建 Vite 前端  http://127.0.0.1:<ephemeral>    │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  AssetServer  127.0.0.1:0   静态资源 + /ready 握手               │
│  Bridge       60630         文件接收 + 主线程导入（既有）         │
│  CommandRouter → WorkflowService / studio_* / host              │
│  MainThreadInvoker          pymxs 唯一入口（强制 marshalling）    │
└──────────────────────────────────────────────────────────────────┘
                    ↕ CDP 9223（页面内 $request）
        隐藏/有头 Edge —— Studio 官网会话（唯一标签页）
```

三条铁律：

1. **前端不碰业务**：只渲染状态与发起 action，所有判定在 Python。
2. **pymxs 只在主线程**：任何 handler 都不得直接调 pymxs，统一走 `MainThreadInvoker`。
3. **容器不裸放**：`dock.setWidget(webview)` 禁止，必须套 8px Qt 容器（P6 实测）。

---

## 3. 目录与构建产物

```text
web/                                  # 新增：前端工程（独立于 Python 包）
  package.json
  vite.config.ts
  index.html
  src/
    main.ts
    host/bridge.ts                    # action 调用、事件订阅、hostReady
    host/types.ts                     # 与 commands.py 的 action/事件类型对齐
    theme.ts                          # Naive UI themeOverrides + zhCN（D-01 基线）
    views/CreateView.vue  UvView.vue  TextureView.vue  MotionView.vue
    views/JobsView.vue    SettingsView.vue
    components/…

src/tripo_max_ai/ui/web/              # 新增：容器与桥（Python 侧）
  __init__.py
  panel_web.py                        # QDockWidget + 8px 容器 + QtWebView + 生命周期
  asset_server.py                     # 127.0.0.1:0 静态服务 + /ready 计数
  bridge_api.py                       # bind_api 暴露的 API 对象（薄壳）
  commands.py                         # action 白名单与路由到 service/studio_*
  protocol.py                         # envelope、错误码、事件名、payload 校验
  dist/                               # Vite 构建产物（.gitignore，打包时生成）
```

构建链：`npm ci && npm run build` → `src/tripo_max_ai/ui/web/dist` → `scripts/build_bundle.py` 一并收进分发包。**仓库不提交 dist**，但打包脚本必须在 dist 缺失时直接失败（避免发出白屏包）。

---

## 4. 层 1：自建前端

| 项 | 决定 | 理由 |
|---|---|---|
| 技术栈 | **Vue 3 + TypeScript + Vite + Naive UI**（D-01 已裁定，见第 14 节） | 构建快、HMR 可用；CSS-in-JS 主题可用一个对象改到底，契合 DIY 需求 |
| 路由 | 单页 + hash 路由，视图对齐现有四入口：创建 / 展UV / 贴图 / 动画，外加任务 / 历史 / 设置 | 与 `docs/02-interaction.md` 信息架构一致，迁移成本低 |
| 宿主访问 | 只用 `window.auroraview.api.<action>()`（P3 实测可用） | 不做 `postMessage` 自造协议，避免双桥 |
| 能力发现 | 启动后调 `app.capabilities`，按返回的 action 白名单渲染入口 | Python 是唯一真相源，前端不硬编码功能开关 |
| 资源来源 | 一律 `http://127.0.0.1:<port>`，**禁止 `file://`** | wry 0.54.4 对 `file://` 直接 panic（P1 实测） |
| 开发模式 | `npm run dev`（5173）→ 插件读 `TRIPOMAX_WEB_URL` 覆盖加载地址 | 改样式热重载，进 Max 只为验集成 |
| 生产模式 | `AssetServer` 提供 `dist`，端口由系统分配 | 无需固定端口，不撞 60630/9223 |
| 敏感数据 | 不落地签名下载 URL、不读 Cookie/Token、不在 console 打请求体 | 沿用现有安全边界 |

**前端状态模型**：单向数据流。所有可变状态来自 action 返回或事件推送；本地只保留 UI 临时态（选中项、展开状态）。不做本地乐观提交——生成类任务是付费动作，必须等 Python 确认。

---

## 5. 层 2：容器（auroraview）

### 5.1 组装规范（P6 定案，照抄）

```python
dock = QtWidgets.QDockWidget("TripoMaxAI", parent)
# M0–M4 用 TripoMaxAI_WebDock，避免与原生面板 TripoMaxAI_Dock 的 QSettings 布局互串；
# M5 切换为主面板时改为 TripoMaxAI_Dock（两个后端互斥，不会同时存在）。
dock.setObjectName("TripoMaxAI_WebDock")

container = QtWidgets.QWidget(dock)
layout = QtWidgets.QVBoxLayout(container)
layout.setContentsMargins(8, 8, 8, 8)          # 让出 dock 的 resize 手柄，禁止改 0
layout.setSpacing(0)

webview = QtWebView(parent=container, url=url, data_directory=udf_dir)
layout.addWidget(webview)
dock.setWidget(container)                       # 不是 setWidget(webview)
```

### 5.2 关键参数

| 项 | 值 | 说明 |
|---|---|---|
| `data_directory` | `%LOCALAPPDATA%\TripoMaxAI\WebView2\dock-<maxPid>` | 独立目录避免 `0x8007139F`；按 pid 隔离支持多开 Max |
| 面板实例 | 进程内单例 | 重复 `register()` 复用并 `raise_()`，不建第二个 WebView |
| 初始停靠区 | `RightDockWidgetArea` | 与现有原生面板一致 |
| 允许区域 | 全部 | 用户可自由停靠 |

### 5.3 生命周期

```text
register()
  ├─ proxy_runtime.arm()/auto_start()        # 既有，不动
  ├─ upstream_bridge.register(...)           # 60630，既有，不动
  ├─ AssetServer.start() → 127.0.0.1:<port>
  ├─ dock + container + webview(url)
  ├─ 等 /ready（第 6 节）→ bind_api → hostReady → show()
  └─ 失败：面板显示降级页（错误码 + 「重试」按钮），不抛异常打断 Max

unregister()
  ├─ 停 ready 轮询与所有 QTimer
  ├─ webview 销毁 → container/dock removeDockWidget + deleteLater
  ├─ AssetServer.stop()
  ├─ upstream_bridge.unregister()            # 既有
  └─ proxy_runtime.auto_stop()                # 既有
```

顺序不可交换：先拆 UI 再停服务，否则 WebView 会向已关闭的端口发请求。

---

## 6. `/ready` 握手协议（最容易踩坑的一环）

**根因回顾**（P3 两轮失败换来）：`bind_api` 在页面导航完成前调用，注入的方法会落在随后被替换的旧文档里，JS 侧只剩空 `api` 对象。`QtWebView.loadFinished` 信号**实测不送达**，不能作为就绪判据。P3 的可行方案是页面自己回报「JS 活着」。

### 6.1 时序

```text
Python                         页面 JS                     AssetServer
  │  start() ─────────────────────────────────────────────▶ listen :0
  │  webview.load(http://127.0.0.1:P/?boot=<nonce>) ──────▶ │
  │                                │  首帧执行               │
  │                                │  fetch('/ready?boot=…') ▶│ readyCount += 1
  │  QTimer 轮询 readyCount(120ms) ◀──────────────────────── │
  │  readyCount 变化 → bind_api(api)                        │
  │  eval_js("__tripo.hostReady()") ─▶ 启用交互               │
```

### 6.2 规则

1. `boot` 为每次 `register()` 生成的一次性 nonce；AssetServer 只接受带当前 nonce 的 `/ready`，防其他进程误触。
2. 就绪判据只用 `readyCount`，**不使用 `loadFinished` 信号**。
3. **每次 readyCount 增加都重新 bind**：刷新或整页导航会换文档，方法会丢。SPA 内部禁止 `location.href` 整页跳转，路由一律 hash。
4. 前端在收到 `hostReady()` 之前显示骨架屏，不发起业务调用；`hostReady` 后再拉 `app.capabilities`。
5. 握手超时 8s：面板显示「宿主未就绪」+ 端口/错误码，允许点「重试」（重建 WebView，不重启 Max）。

### 6.3 失败矩阵

| 现象 | 判据 | 处置 |
|---|---|---|
| 端口监听失败 | `bind()` 异常 | 换端口重试 3 次，仍失败 → 降级页 |
| 握手超时 | 8s 无 ready | 降级页 + 提供「打开诊断」按钮（显示端口、UDF 路径、WebView2 版本） |
| `bind_api` 抛错 | 异常栈 | 记录后重试一次；仍失败 → 降级页 |
| hostReady 未回 | 3s 无回执 | 视为前端资源损坏，提示重装/重建 dist |
| 白屏 | ready 从未命中 | 优先查 dist 是否存在、CSP 是否挡了脚本 |

---

## 7. 命令契约

### 7.1 Envelope

JS 侧（同步返回，P3 已验证 await 可用）：

```js
const res = await window.auroraview.api.invoke({ action, payload });
// res = { ok: true, data, jobId? } | { ok: false, error: { code, message, retryable } }
```

Python 侧统一入口 `CommandRouter.dispatch(action, payload) -> dict`（M1 落地；`commands.py`）。

| 字段 | 类型 | 说明 |
|---|---|---|
| `action` | string | 必须是白名单内的点号名，如 `assets.list` |
| `payload` | object | 按 action 校验，未知字段拒绝（防契约漂移） |
| `jobId` | string? | 异步 action 返回，用于取消与事件关联 |

**同步 vs 异步**：handler 必须 50ms 内返回。耗时动作用「受理即返回」——立即回 `{ok: true, jobId}`，后续通过事件推送进度与结果。M1 实测：假服务故意阻塞 600ms，Qt 主线程心跳最大间隔 **78ms**，Max 不会卡（`verification/m1-job-summary.json`）。

**前端不需要自己拼**：`bridge.invoke()` 见到 `jobId` 会自动挂 `job.result` / `job.error` 监听并 resolve 成同一个 Promise，调用方写法与同步 action 完全一致。桥未就绪时先等 `hostReady`（最多 10s）而不是立刻抛 `E_BRIDGE_MISSING`——页面 JS 早于 `bind_api` 存活是刷新后的常态。

### 7.2 事件推送

```python
webview.eval_js("window.__tripo.emit(%s, %s)" % (json.dumps(name), json.dumps(payload)))
```

- Python 侧先 `json.dumps` 再嵌入字符串字面量，**不做手工拼接**（防注入与引号破坏）。
- 事件只推「状态变化」，不推全量列表；前端收到后按需调 `assets.list` 增量刷新。
- **线程约束（M1 实证）**：job 在 `TripoMaxAIJob` 线程里产生，`eval_js` 只能在主线程调。通道是 `_EventBus(QtCore.Signal)` + `QueuedConnection`，worker 只发信号，主线程槽函数再推 JS。直接在工作线程 `eval_js` 会崩。

| 事件 | 载荷 | 状态 |
|---|---|---|
| `job.result` | `{jobId, action, data}` | M1 已实现 |
| `job.error` | `{jobId, action, error:{code,message,retryable,detail?}}` | M1 已实现；`detail` 于 M3a 增加 |
| `app.notice` | `{level, message}` | M1 已实现（暂无生产者） |
| `host.ready` | `{}` | 保留（当前用 `window.__tripo.hostReady()` 直调） |
| `job.progress` | `{jobId, phase, stage, percent?, bytes?}` | **M3a 已实现**（导出/下载阶段） |
| `session.changed` | `{loggedIn, region, accountName?}` | M3b 需要时启用 |

`job.progress` 的 `phase` 取值为 `submitting → submitted → exporting → downloading → downloaded`，前端据此显示「提交导出… / 导出中 40% / 下载中」。**进度事件不进状态文件**——每 2 秒一条会把 `web-panel-status.json` 刷爆。

事件名在 `protocol.EVENT_NAMES` 白名单里定死，未登记的名字 `event()` 直接抛错，避免前后端拼写漂移。

### 7.3 action 清单

命名对齐 `contracts/studio-channel.json` 的既有 action，不另造一套词汇。

| action | 本期 | 说明 |
|---|---|---|
| `app.capabilities` | M0 ✅ | 返回版本、region、可用 action、`mutating`/`paidActions` |
| `app.ping` | M0 ✅ | 连通性自检 |
| `app.job` | M1 ✅ | 按 jobId 查状态（刷新后丢了事件也能对账） |
| `auth.state` | M3c ✅ | 登录态判定（**不启动浏览器**：一次 `size=1` 的只读查询，401 即未登录） |
| `auth.begin` | M3c ✅ | 确保后台浏览器 + 打开工作台，再判定登录态（隐藏窗口，最长 12s） |
| `auth.send_code` | M3c ✅ | 由官网页面发短信验证码（值走 CDP `arguments`，**不拼 JS 源码**） |
| `auth.verify` | M3c ✅ | 提交验证码并等待登录态落地（最长 9s，失败转人工） |
| `auth.reveal` | M3c ✅ | 把插件自己启动的 Edge 显示到前台（只认自己记录过的 PID） |
| `assets.list` | M2 ✅ | 只读资产列表（零风险首条真实链路） |
| `asset.export` | M3a ✅ | **付费**：提交一次 Studio FBX 导出 → 轮询 → 下载（job 通道，最长 240s） |
| `asset.resume` | M3a ✅ | 接回已提交的导出继续下载，**不会重新提交**（超时/关面板后救场） |
| `asset.import` | M3a ✅ | 解包 ZIP + 导入当前场景（**同步执行**，pymxs 只能主线程） |
| `model.generate` | M3b ✅ | **付费**：提交一次文生任务，**几秒返回 localJobId**（不在这里等生成） |
| `model.status` | M3b ✅ | 查询本地任务 → Studio 任务状态与进度（只读，前端每 3s 轮询） |
| `model.jobs` | M3b ✅ | 最近任务列表（任务记录落盘，关面板/重启 Max 后仍可接回） |
| `model.export` | M3b ✅ | **付费**：把已生成成功的模型导出 → 轮询 → 下载（走 `text.*`，不是 `asset.export`） |
| `parts.segment` / `parts.complete` / `mesh.retopology` | M4 | 四项工作流迁移 |
| `texture.generate` / `texture.repaint` / `texture.upscale` / `texture.pbr` | M4 | 同上 |
| `rig.generate` / `animation.generate` | M4 | 同上 |
| `mesh.uv` | M4 | 展UV |
| `input.upload` | M4 | 参考图上传 |

**原计划的 `asset.download` / `asset.import_to_max` 并未按独立 action 实现**，原因见 §13.2：
下载必须绑定「哪一次导出」（否则就是拿 URL 直连），导入必须同步且同源可验证。
拆成三个 action 反而放宽了接口面，所以合并为 `asset.export`（一步到位）+
`asset.resume`（只接回）两个入口，导入单独一个 `asset.import`（只接受本机导出目录里的文件）。

**禁止**：`exec`、`eval`、`script.run`、`python.*` 一类通用执行 action。宿主只暴露受控用例。

### 7.4 错误码

| 码 | 含义 | 前端表现 |
|---|---|---|
| `E_BAD_ACTION` | 不在白名单 | 记日志，不提示用户 |
| `E_BAD_PAYLOAD` | 字段缺失/越界 | 表单内联报错 |
| `E_NOT_LOGGED_IN` | 无 Studio 会话 | 引导登录 |
| `E_STUDIO_UNAVAILABLE` | 页面不可用/多标签 | 提示「重开 Studio 会话」 |
| `E_TIMEOUT` | 上游超时 | 可重试 |
| `E_CANCELLED` | 用户取消 | 静默 |
| `E_HOST_BUSY` | 场景写事务进行中 | 提示稍后 |
| `E_INTERNAL` | 未分类异常 | 提示 + 摘要（不含 URL/凭据） |
| `E_EXPORT_FAILED` | Studio 导出任务未成功 | 报原因；**不给「重试」**（重试=再花钱） |
| `E_EXPORT_UNKNOWN` | 提交结果未知（可能已提交） | 让用户去 Studio 核对，禁止重发 |
| `E_IMPORT_FAILED` | 导入 Max 失败 | 显示原因，场景已回滚 |
| `E_QUOTA` | 导出额度不足 | 引导去官网充值 |

错误信封可带 `detail`（结构化补充信息）。M3a 用它回传超时任务的 `studioJobId`，
前端据此给「接回」按钮——**不能**把这个 ID 拼进 message，那样前端只能当文案显示。`E_EXPORT_*` 与 `E_QUOTA` **不在** `RETRYABLE_CODES` 里：这几个码的重试语义是「重新提交」，会二次计费，必须重新走用户确认。

前端本地错误码（不经过 Python，只用于前端自诊断）：

| 码 | 含义 | 触发点 |
|---|---|---|
| `E_BRIDGE_MISSING` | `auroraview.api.invoke` 不存在 | 等 10s 仍未 `hostReady` |
| `E_BRIDGE_TIMEOUT` | 等 `hostReady` 超时 | 同上 |
| `E_BAD_ENVELOPE` | 宿主返回非信封结构 | 契约被改坏 |

---

## 8. 线程模型

P3 里 handler 直接调 pymxs 建盒成功，但**没有证明回调发生在主线程**。设计上不赌这一点：

| 层 | 线程 | 约束 |
|---|---|---|
| `bind_api` handler | WebView/Qt 回调线程（实施时用 `threading.get_ident()` 记录实证） | 不做重活，不碰 pymxs |
| 场景操作 | Max 主线程，经 `MainThreadInvoker.run(fn, timeout_ms)` | 一次一个写事务；超时抛 `E_HOST_BUSY` |
| 网络/IO | 后台线程池 | 结果经 Qt 信号回主线程，再由主线程 `eval_js` |
| 事件推送 | 主线程 | `eval_js` 必须在主线程调用 |

`MainThreadInvoker` 实现优先级：`QMetaObject.invokeMethod(BlockingQueuedConnection)` → 退化到 `QTimer.singleShot(0, …)` + `threading.Event` 等待。禁止在 handler 里 `time.sleep`。

---

## 9. 端口与目录分配

| 用途 | 端口 | 绑定 | 归属 |
|---|---|---|---|
| AssetServer（前端静态资源 + `/ready`） | **0（系统分配）** | `127.0.0.1` | 本设计新增 |
| Vite 开发服务器 | 5173 | `127.0.0.1` | 仅开发期 |
| Bridge 导入服务 | 60630 | 既有 | 不变 |
| Studio CDP | 9223 | 既有 | 不变 |
| 代理内核 | 既有配置 | 既有 | 不变 |

| 目录 | 用途 |
|---|---|
| `%LOCALAPPDATA%\TripoMaxAI\WebView2\dock-<pid>` | 面板 UDF（按 pid 隔离） |
| `%LOCALAPPDATA%\TripoMaxAI\web-panel-status.json` | 握手/降级诊断状态（只记端口、计数、错误码） |
| `<data-root>`（ASCII） | 既有 workflow.sqlite / artifacts / incoming |

端口一律 `127.0.0.1`，**禁止 `0.0.0.0`**；AssetServer 不注册为系统服务、不改防火墙。

---

## 10. 安全边界

1. **AssetServer 只读**：仅 `GET` 静态文件与 `/ready`；无目录穿越（`resolve()` 后校验前缀）；不带 cookie、不做鉴权（静态资源无敏感内容）。
2. **命令白名单**：action 表硬编码，payload 严格校验，未知字段拒绝。
3. **凭据零接触**：前端不读 Cookie/Token；Python 侧沿用「不落盘签名 URL」的既有规则（`contracts/studio-channel.json` 的 `signedUrlMustNotBePersistedInLogs`）。
4. **CSP**：`default-src 'self'; img-src 'self' data: blob: https:; connect-src 'self' http://127.0.0.1:*; style-src 'self' 'unsafe-inline'`。生产不放开 `unsafe-eval`。
5. **日志**：错误摘要截断 500 字符；URL 只留 host+path，查询串丢弃。

---

## 11. 生命周期与 P5 验收

`register` 顺序：代理 → 60630 → AssetServer → 面板 → 握手。`unregister` 严格逆序。

**P5 检查表**（实施后真机逐项过，结果落 `verification/ui-integration-p5.json`）：

| 项 | 通过标准 |
|---|---|
| 重启保留 | 重启 Max 后插件加载、面板重建、停靠位置与尺寸恢复（`QSettings("TripoMaxAI","Dock")` 存 `saveGeometry/saveState`） |
| 关闭再开 | 关面板后菜单可重开，不重建 WebView 进程泄漏 |
| DPI | 125% / 150% 下文字与控件不模糊、不裁切 |
| 中文输入 | WebView2 内 IME 正常（重点：候选框位置） |
| 多显示器 | 拖到副屏后停靠/浮动正常 |
| 卸载 | `unregister()` 后无残留 msedgewebview2 子进程、端口释放 |
| 与原生面板并存 | 两套面板不同 objectName；切换开关不产生两份业务状态 |

已知事实：停靠态 `QDockWidget` **不是顶层窗口**，按标题找 HWND 会落空，抓图退回 Max 主窗口（P2 结论，P5 仍适用）。

---

## 12. 分期与验收

| 阶段 | 交付物 | 通过标准 |
|---|---|---|
| **M0 骨架** | `web/` Vite 工程 + `asset_server.py` + `panel_web.py` + `protocol.py` + `app.ping` / `app.capabilities` | Max 内停靠成功、8px 手感正常、握手日志齐全、刷新后仍可调用 |
| **M1 契约层** | `commands.py` 路由 + 错误码 + 事件通道 + 降级页 | 未知 action 返回 `E_BAD_ACTION`；协议单测（Max 外）全过 —— **已完成（15/15, 7/7）** |
| **M2 首条真实链路** | `assets.list` 只读接入 + 资产列表视图 | 真机列出当前账号资产；分页与失败态正常；零付费动作 —— **真机验收通过 10/10（2026-11-14，证据 `verification/web-m2-real-max.json`）** |
| **M3a 导出 → 导入** | `asset.export` / `asset.resume` / `asset.import` + 付费确认 + 进度事件 | 真机选一条资产 → 确认 → 导出 → 下载 → 场景里出现模型；**零费用部分已验 13/13，真机导出待做**（`verification/m3a-export-ready.json`） |
| **M3c 面板内登录** | `auth.*` 五个 action + `LoginGate.vue` | 面板里输手机号/验证码即完成登录，浏览器全程隐藏；结构不符自动弹窗转人工 —— **离线探针 9/9 + 单测 23 项已过，真机登录待验**（`verification/m3c-login-probe.json`） |
| **M3b 生成链路** | `model.generate` / `model.status` / `model.jobs` / `model.export` + `Generate.vue` | 复用 M3a 的付费确认；提交 → 轮询进度 → 导出 → 导入 —— **零费用探针 20/20，真机生成待验（会消耗一次生成额度）**（`verification/m3b-generate-ready.json`） |
| **M4 工作流迁移** | 展UV / 贴图 / 动画 / 拆补 / 重拓扑视图 | 与原生面板功能对齐，逐项真机过 |
| **M5 切换与收尾** | 原生面板降为兜底开关、打包集成、P5 全过 | `dist` 进包；离线安装可用；P5 检查表全绿 |

切换开关：`TRIPOMAX_UI_BACKEND=web|native`（默认 `web`，M5 前默认 `native`）。同一时刻只允许一个后端创建业务 `WorkflowService`，避免双份状态。

### M0 实施记录（2026-11-14）

已落地文件：

| 文件 | 作用 |
|---|---|
| `web/`（package.json / vite.config.ts / index.html / src/*） | Vue 3 + TS + Naive UI；产物写 `src/tripo_max_ai/ui/web/dist`；`emptyOutDir:false` 规避本环境删除守卫 |
| `src/tripo_max_ai/ui/web/protocol.py` | 信封与 8 个错误码、payload 校验 |
| `src/tripo_max_ai/ui/web/commands.py` | action 白名单与路由；M0 仅 `app.ping` / `app.capabilities` |
| `src/tripo_max_ai/ui/web/asset_server.py` | `127.0.0.1:0` 静态服务、`/ready` 计数与 boot 校验、`/__diag` 诊断页、CSP、dist 缺失兜底页 |
| `src/tripo_max_ai/ui/web/panel_web.py` | QDockWidget + 8px 容器 + QtWebView；ready 轮询、重绑、hostReady 推送、状态文件 |
| `scripts/run_web_panel.py` / `.ms` | Max 内入口（`.ms` 只负责 `python.ExecuteFile`） |
| `scripts/preflight_web_m0.py` | Max 外 16 项预检（资产服务、握手、契约） |

Max 外证据（系统 Python 3.12 与 **Max 自带 Python 3.10.8** 均 16/16 通过）：

- `dist` gzip 总体积 **85.4KB**（阈值 300KB）
- `/ready`：正确 boot → 204 且计数 +1；错误 boot → 403 且不计数
- `app.ping` / `app.capabilities` 正常；未知 action → `E_BAD_ACTION`；非对象 payload → `E_BAD_PAYLOAD`
- `vue-tsc --noEmit` 零错误；`pyflakes` 零告警

真机结果（2026-11-14 15:59，Max 2024 进程内实跑，`scripts/run_web_panel.ms` → 面板出现并亮绿）：

| 项 | 结果 | 证据 |
|---|---|---|
| 停靠创建 | 通过 | Dock 出现，objectName `TripoMaxAI_WebDock` |
| WebView2 加载 | 通过 | `stages.webview.ok`，UDF `…\WebView2\dock-39600` |
| `/ready` 握手 | 通过 | `readyHits=1`、`bindCount=1` |
| hostReady 推送 | 通过 | `hostReadySent=true` |
| `app.capabilities` | 通过 | `capabilitiesAck=true` |
| **回调线程** | 通过 | `MainThread#27032` —— API 回调落在 Qt 主线程，可安全触达 Max |
| `app.ping` 往返 | 通过 | `actions=['app.capabilities','app.ping']` |
| 异常 | 无 | `errors=[]` |

自动化复采：`python scripts/record_web_m0_acceptance.py` → `verification/web-m0-real-max.json`（8/8）。
仍未覆盖（M1 补齐）：8px 拖拽手感的逐像素确认、页面刷新后的重绑行为、中文 IME 候选框位置。

状态文件 `%LOCALAPPDATA%\TripoMaxAI\web-panel-status.json`。

### M1 实施记录（2026-11-14，契约层）

| 文件 | 变更 |
|---|---|
| `protocol.py` | 8 错误码 + `RETRYABLE_CODES` 自动推导；`EVENT_NAMES` 白名单；`envelope_job`；`pick_int` / `pick_enum` / `reject_unknown`（bool 不算 int） |
| `commands.py` | `ActionSpec` 注册表（白名单即权限）；job 通道（uuid12，保留最近 40 条）；`AssetsService` 包 Studio 只读通道；错误映射（会话类 → `E_NOT_LOGGED_IN`，结构变化 → `E_STUDIO_UNAVAILABLE` 可重试） |
| `panel_web.py` | `_EventBus(QtCore.Signal)` + `QueuedConnection` 跨线程推事件；Studio 偏好复用原生 QSettings（region / port）；状态文件记录 `lastEvent` / `lastJob` / `jobsDone` |
| `web/src/host/bridge.ts` | `invoke` 遇 `jobId` 自动等事件；桥未就绪先等 `hostReady`（10s） |
| `tests/test_web_protocol.py` | 24 项离线单测（信封 / 校验 / 路由 / job / 归一化 / 错误映射） |

证据：

- `scripts/preflight_web_m1.py` → **15/15**（含 M0 的 16 项回归、24 项单测、job 通道、零付费断言、gzip 102.2KB、dist 无残留）
- `scripts/probe_m1_job.py` → **7/7**（真 Qt + 真 WebView2 + 真前端产物）：假服务阻塞 600ms，`serviceThread=TripoMaxAIJob`，Qt 主线程心跳最大间隔 **78ms**，`job.result` 抵达前端，`lastJob.state=done`。证据 `verification/m1-job-summary.json`
- `scripts/prune_web_dist.py`：`emptyOutDir:false` 导致的旧 bundle 堆积（288KB→102KB gzip），用 `SHFileOperationW` 送回收站

### M2 实施记录（2026-11-14，首条只读链路）

- 前端 `web/src/AssetList.vue`：筛选（全部/已绑骨/已贴图/智能网格）、分页（12/页）、加载/空/错误三态、错误码文案映射（`E_NOT_LOGGED_IN` 直接引导去登录）。
- `Panel.vue` 改为「资产 / 概览」双页签，默认落在资产；握手 8s 未完成显示降级卡（重载面板 + 看诊断）。
- 数据来源：`assets.list` → `/v2/studio/assets/v2`（GET，只读）。**零付费**：`mutating` 与 `paidActions` 均为空，`app.capabilities` 每次握手回传。

### 13.1 M2 真机事故与架构修正（2026-11-14，必须视为硬约束）

真机首跑返回 `E_STUDIO_UNAVAILABLE`。前端显示的「Studio 页面未就绪」是**通用兜底文案**，
把真实原因完全遮住了；查状态文件才定位到两层问题。

**成因一（架构分层错误，主要）**：初版 `AssetsService._get_channel()` 直接在 Max 进程内
`create_readonly_studio_channel()`，而 `StudioBrowserTransport._evaluate` 第一行是
`import websocket`（`websocket-client` 做 CDP 客户端）。Max 内嵌 Python 3.10 的
site-packages 只有 `PySide2 / pymxs / qtmax`，`%LOCALAPPDATA%\TripoMaxAI\probe_deps`
也只有 `auroraview / qtpy / packaging`——**没有 `websocket-client`**。
既有模块注释其实早已写明「不要在 Max 中安装或混用依赖」，即 CDP 必须留在外部解释器里。

**成因二（配置漂移）**：`QSettings` 里 `studioRegion = ov`（界面选择）与
`studioSessionRegion = cn`（会话）不一致，而面板读的是后者。CDP 上实际页面是
`studio.tripo3d.com`（对应 `cn`）。拿配置当判据在多键并存时必然出错。

**修正（已落地）**：

| 项 | 修正后 |
|---|---|
| 数据层位置 | `ui/web/studio_link.WorkerBridge` → 外部解释器 `studio_worker.py --oneshot`（读一行 JSON、写一行 JSON、退出），复用同一份 `dispatch` 表，与常驻 worker 不会漂移 |
| 解释器发现 | `TRIPOMAXAI_STUDIO_PYTHON` → `QSettings.studioSessionPython` → `find_external_python()` |
| 区域判定 | `detect_region(port)` 读 CDP `/json/list`，按实际打开的 Studio 页面判定；`region=""` 为 auto，**每次调用重新探测**，用户切站点无需重启面板 |
| 子进程细节 | `CREATE_NO_WINDOW`（不闪黑框）、`PYTHONPATH` 指向 `src`、禁代理读 CDP、超时 60s |
| 错误透传 | `session_unavailable` 的 `message` 原样映射到 `E_STUDIO_UNAVAILABLE`；前端改为**具体原因优先**，通用建议只作补充行 |

**实测**（`scripts/probe_m2_worker_bridge.py`，Max 未启动，证据 `verification/m2-worker-bridge.json`）：
CDP 可见 1 个页面 → 判定 `cn` → 找到外部解释器 → `assets.list` 返回 `ok=true, count=3`；
单次往返 **0.44s**（`python.exe` 冷启动约 0.4s，可接受，暂不引入常驻管道）。

**教训**：凡是在 Max 进程内新增依赖，先确认该依赖在内嵌 Python 里是否存在；
`E_*` 错误码到用户文案之间**不能有信息丢失层**，否则真机排障只能靠翻状态文件。

**真机复测（2026-11-14 16:55，Max 2024 内）**：资产列表正常显示，10/10 通过
（`scripts/record_web_m2_acceptance.py` → `verification/web-m2-real-max.json`）：

| 检查 | 实测 |
|---|---|
| `assets.list` 完成 | `state=done` |
| 数据层线程 | `TripoMaxAIJob#7212`（**不占主线程**） |
| 回调线程 | `MainThread#18540` |
| 用户操作次数 | `jobsDone=6`（初载 + 翻页 + 切筛选） |
| 单次往返 | **1.0s**（比 Max 外 0.44s 慢，含子进程冷启动；< 5s 阈值） |
| job 失败 / 链路异常 | 均空 |

1.0s 的翻页延迟在可接受范围内；若 M3 之后出现高频刷新，再考虑把一次性子进程升级为
常驻管道（复用 `studio_worker.py` 的主循环，协议已经是行 JSON，改造成本低）。

### 13.2 M3a 导出导入的实施决策（2026-11-14）

**为什么不拆 `asset.download` / `asset.import_to_max`**：初版设计里它们是两个独立 action，
但那样「下载」就必须接受任意 URL 或任意 job 号，接口面被放宽；「导入」也会退化成
「给个路径就导入」。实际实现合并成：

- `asset.export`：一次调用完成 **提交导出 → 轮询 → 下载**，中间不落任何可被外部操纵的参数；
- `asset.resume`：只接受一条**已存在**的本地任务号，语义是「继续等」，不可能创建新任务；
- `asset.import`：只接受**本机导出目录内**的文件（`allowed_roots` + `Path.relative_to`），
  ZIP 解包复用 `artifacts.safe_relative`（防 zip slip / 压缩炸弹）。

**三个必须守住的点**（都已有自动化断言）：

| 约束 | 为什么 | 守在哪 |
|---|---|---|
| 一次调用只提交一次导出 | 重试 = 第二次付费任务，用户不知道 | `preflight` 断言 `asset_export.py` 里 `"asset.export"` 字面量只出现 1 次；单测 `test_timeout_..._does_not_resubmit` |
| 导入必须同步在主线程 | `pymxs` 在后台线程访问场景会随机崩 Max | `asset.import` 注册为 `slow=False`；单测 `test_import_refuses_off_main_thread` |
| 慢动作参数在 dispatch 阶段校验 | 否则「点确认 → 立刻拿到 jobId → 2 秒后报参数错」，用户以为任务已提交 | `ActionSpec.validate` 在 dispatch 里同步执行 |

**oneshot 的 workflow 缺口**：`studio_worker.py --oneshot` 原来以 `workflow=None` 调 dispatch，
而 `asset.*` 需要 `StudioTextWorkflow`（导出/下载的任务记录写在其 `data_root` 下）。
结果是所有 `asset.*` 一律返回「国内 Studio 资产流程不可用」——看起来像区域问题，实则是漏了构造。
修法：oneshot 也构造 workflow，并由 `WorkerBridge` 传 `--data-root`
（`resolve_data_root()`：env → QSettings → `<repo>/runtime`，与 `bootstrap` 默认值一致）。
**这条必须在 Max 外用「不存在的 job_id」验证**：修复后 `asset.query` 报「本地任务不存在」，
修复前报「流程不可用」——错误码相同，只能看 message（`scripts/probe_m3a_export_ready.py`）。

**付费授权（D-02）**：`asset.export` / `asset.resume` 标 `paid=True`，
`app.capabilities.features.paidActions` 回传 `['asset.export','asset.resume']`，
前端点击后必须弹确认框写明「会创建一次真实 Studio FBX 导出，可能消耗额度」。
`test_web_protocol.py` 里对 `mutating` / `paidActions` 的**精确列表**断言是付费面护栏：
新增任何写动作都会让它失败，逼着人复核一遍。


---

## 13. 风险登记

| 编号 | 风险 | 影响 | 缓解 |
|---|---|---|---|
| R-01 | 页面刷新后 `bind_api` 重入行为未知 | 方法丢失、面板假死 | **已实证并修复（2026-11-14）**：auroraview `bind_api` 对 namespace 幂等（`allow_rebind` 默认 False），刷新后再调被静默跳过 → JS 侧 `api.*` 全丢。修复：`panel_web._bind` 直通核心层 `core.bind_api(api, "api", allow_rebind=True)`；探针 `scripts/probe_r01_rebind.py` 四检查点全过（证据 `verification/r01-rebind-*.json`） |
| R-02 | WebView2 UDF 被占（`0x8007139F`） | 面板起不来 | 按 pid 隔离目录；启动失败换目录重试一次 |
| R-03 | Qt 5.15 + WebView2 混合 DPI | 模糊/裁切 | P5 专项；必要时设 `QT_ENABLE_HIGHDPI_SCALING` 并锁缩放策略 |
| R-04 | WebView2 内 IME 候选框错位 | 中文输入不可用 | P5 专项；退路是外置输入框 |
| R-05 | 长任务阻塞主线程 | Max 卡顿 | handler 50ms 硬约束 + 后台线程池 + 事件推送 |
| R-06 | `dist` 未构建被打包 | 白屏 | 打包脚本硬校验；M0 加启动自检 |
| R-07 | 两套面板并存导致双份状态 | 数据错乱 | 后端开关互斥；objectName 不同 |
| R-08 | Studio 官网改版 | 数据层脚本失效 | 前端零感知；数据层按既有 DOM 脚本维护 |
| R-09 | Max 内嵌 Python 缺第三方依赖（如 `websocket-client`） | 数据层在真机直接不可用 | **已闭环（2026-11-14）**：数据层一律经外部解释器 `studio_worker.py --oneshot` 执行；Max 进程内只允许标准库 + PySide2 + auroraview。新增依赖前必须核对 `D:\Max\3ds Max 2024\python\Lib\site-packages` |
| R-10 | 区域配置多键漂移（`studioRegion` / `studioSessionRegion`） | 指向错误域名、页面找不到 | 运行时一律 `detect_region()` 按 CDP 实际页面判定；配置只用于显示回退 |
| R-11 | 导出失败后被自动重试 → **重复计费** | 用户额度被静默多扣 | 导出流程只在一处提交（`asset_export.export_and_download`）；`E_EXPORT_*` 不进 `RETRYABLE_CODES`；超时保留 `studioJobId` 走 `asset.resume` 接回；preflight 断言字面量只出现 1 次 |
| R-12 | 在后台线程碰 `pymxs`（如把导入丢进 job 通道） | 随机崩 Max / 场景损坏 | `asset.import` 注册为同步动作（`slow=False`），并在 handler 里显式拒绝非主线程调用 |
| R-13 | `asset.import` 被当成任意文件导入接口 | 读取本机任意文件、把任意内容塞进场景 | `allowed_roots()` 限定到 `<data_root>/studio_tasks`；`Path.relative_to` 校验；ZIP 复用 `artifacts.safe_relative` 与大小/条目上限 |

---

## 14. 决策记录

### D-01 前端框架与组件库：Vue 3 + Naive UI（2026-11-14 用户确认）

**结论**：`Vue 3 + TypeScript + Vite + Naive UI`。按需引入用 `unplugin-vue-components` + `NaiveUiResolver`，locale 固定 `zhCN / dateZhCN`。

**判断权重**：这个项目里“组件数量”不是决定因素。面板常驻宽度只有 360–480px，决定长期成本的是三件事——窄面板下的密度、能否摆脱组件库自带的视觉身份、WebView2 冷启动要拉多少资源。

| 维度 | Naive UI | TDesign Vue Next | 本项目取舍 |
|---|---|---|---|
| 主题定制 | `themeOverrides` 单对象，CSS-in-JS，无全局样式表 | Design Token（`--td-*` CSS 变量），运行时换肤 | Naive 略优：不用与全局 CSS 角力 |
| 默认视觉身份 | 中性克制，容易改到“看不出组件库” | 腾讯企业级设计语言，辨识度高 | **Naive 明显优**：DIY 是硬需求 |
| 包体 | 组件独立 ESM，按需 tree-shake，最小组合约 30–40KB gz | 全量约 200–250KB，按需可降但基础更重 | Naive 优：冷启动更轻 |
| 复杂组件 | 表格/树虚拟滚动默认开启，够用 | Table / Tree / Form / Upload 更全 | TDesign 优，但本项目用不上 |
| 暗色模式 | `:theme="darkTheme"` 一行 | `theme-mode="dark"` 一行 | 平手 |
| 维护 | TuSimple/社区，2026 仍按周发版（2.44.x） | 腾讯多团队共建，MIT | 平手 |

**否决 TDesign 的理由**：它的优势集中在“复杂中后台开箱即用”（多列资产表格、列设置、批量操作），本项目主体是生成表单 + 资产列表，用不上；其设计语言辨识度高，反而要先花力气对冲。

**翻案条件**（出现任一条再重新评估）：面板需要多列资产表格 + 列设置 + 批量操作；或必须与公司其他腾讯系产品视觉统一。

**M0 主题基线**（一次性定死，组件内不再写零散样式）：

```ts
import type { GlobalThemeOverrides } from 'naive-ui'

export const themeOverrides: GlobalThemeOverrides = {
  common: {
    primaryColor: '#2F6BFF',
    primaryColorHover: '#4A80FF',
    borderRadius: '6px',
    fontSize: '13px',
    heightSmall: '28px',
  },
  Button: { paddingSmall: '0 10px' },
  DataTable: { thFontSize: '12px' },
  Card: { paddingSmall: '12px 14px' },
}
```

**三条易踩的坑**（M0 就位时必须处理）：

1. `useMessage()` / `useDialog()` 必须包在 `n-message-provider` / `n-dialog-provider` 内，否则静默失效、无报错。
2. 不传 `locale` 时默认 `enUS`——日期选择器、分页文案会变英文，必须显式传 `zhCN / dateZhCN`。
3. 暗色主题只是组件换色，`body` 背景不会自动跟随；需要 `n-global-style` 或自己在容器上设底色。

**M0 验收指标**：构建后 `dist` 的 **gzip 总体积不超过 300KB**；超出则回头砍组件与图标方案。这个数字比任何选型文章都诚实。

**禁止**：同项目混用第二套组件库（样式与设计语言会打架）；不为“以后可能用到”而全量注册组件。

### 14.2 待裁定项

1. **原生面板保留周期**：建议保留到 M5 完成后再评估下线，避免回退无路。
2. **是否做 i18n**：现有面板为中文硬编码；Web 层可顺带引入轻量方案，成本可控但非必需。

---

## 15. 与既有文档的关系

- 容器选型与探针结论：[BRANCH-ROUTES.md](BRANCH-ROUTES.md)（P0–P6 证据）
- 数据层动作语义：[STUDIO-CHANNEL.md](STUDIO-CHANNEL.md)、`contracts/studio-channel.json`
- 登录设计：[PLUGIN-LOGIN-DESIGN.md](PLUGIN-LOGIN-DESIGN.md)
- 后台会话与 CDP 约束：[STUDIO-BACKGROUND-SESSION.md](STUDIO-BACKGROUND-SESSION.md)
- 主线程与宿主边界：[03-architecture.md](03-architecture.md)
