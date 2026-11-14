# 原版 Tripo 3ds Max Bridge 研究报告

> 研究对象：`E:/AIPJ/Tripo3dsMaxAI/Tripo3d_3dsMax_Bridge`（官方 Bridge，v1.0.2，约 3550 行 Python + 1.6MB vendored 依赖）
> 对照对象：本项目 `TripoMaxAI`（Web 面板主线 + `upstream_bridge/` 已内嵌原版 core）
> 目的：把原版踩过的坑、绕过的障碍提前吸收，避免在 M3b 之后重犯。

---

## 0. 结论摘要（三句话）

1. **原版最值钱的一条经验是「依赖必须自带」**：它把整个 `websockets`（纯 Python，1.6MB）塞进 `lib/`，因为 Max 内嵌 Python 不能 `pip install`，而用户机器也不会恰好有 Python 3.12。我们目前的 `WorkerBridge` 依赖「外部解释器 + websocket-client」，是本项目**最大的分发风险**。
2. **原版在「导入 Max」这一环的踩坑密度最高**：非 ASCII 路径会让 FBX 内嵌贴图静默丢失（白模）、`.fbm` 目录不能紧跟导入后删除、pymxs 连 `getDir()` 都不能在后台线程调。这些坑我们只覆盖了一部分。
3. **原版的工程纪律反而比它功能更值得抄**：端口重试、版本矩阵、菜单双后端、安装期 `sys.modules` 驱逐。我们缺的第 2 项（Max 2025+ 菜单）会在新版本上表现为「装了但没菜单」。

---

## 1. 两套架构对照

| 维度 | 原版 Bridge | 本项目（M3 主线） |
|---|---|---|
| 数据通路 | Studio 网页 → **WS 60630** → Max 内 asyncio server | Studio 网页 → **CDP 9223** → 外部解释器 oneshot ←stdin/stdout JSON→ 面板 |
| 依赖位置 | 自带 `lib/websockets`（纯 Python） | 依赖外部 Python + `websocket-client` |
| 文件落地 | 浏览器分块上传（WS 二进制帧） | **HTTP 直连 CDN 流式落盘** |
| 主线程交接 | asyncio 线程 → Queue → `QTimer(500ms)` 轮询 | Qt Signal → QueuedConnection → 主线程槽 |
| 导入 | `ModelImporter` + PBR 补挂 | `MaxHost.import_model`（复用原版 PBR 补挂） |
| UI | QDockWidget（Qt 手绘，948 行） | WebView2 + Vue（浏览器内核） |
| 持久化 | plugcfg JSON + `.mnux` | QSettings + `runtime/*.json` |

两条路各自成立。**原版的「纯 Python 依赖自带」是对我们最有迁移价值的一条**，其余多数是「导入/安装」层面的硬约束，与通路无关。

---

## 2. 值得照搬的经验

### 2.1 依赖自带，而不是假设环境（P0）

原版：`lib/websockets/` 整个包随插件分发，`from ..lib.websockets.server import serve`，无 C 扩展、1.6MB。

我们：`WorkflowService` 不需要，但 `WorkerBridge` 必须有 `websocket-client`，解释器按 `TRIPOMAXAI_STUDIO_PYTHON` → QSettings → `find_external_python()` 三级查找（`studio_link.py:110`）。**换一台没装 Python 3.12 的机器，整条导出/资产链路直接不可用**。

关键事实：我们仓库里已经有原版 vendored 的 `upstream_bridge/lib/websockets`（纯 Python，无 `.pyd`/`.so`）。这意味着**可以在 Max 内嵌 Python 3.10 里直接跑 CDP 连接**，不必再要外部解释器。

收益：去掉「用户须装 Python」前置条件、省掉每次 oneshot 约 1 秒冷启动、少两个失败面（解释器路径、`PYTHONPATH`）。
代价：需要在 Max 3.10 下验证该 websockets 版本 + 现有 `studio_browser_transport` 的兼容性；连接生命周期从「每次一进程」变成「常驻连接」，需要断线重连。

> 备选（更保守）：保持外部解释器，但把 `websocket-client` 也 vendored 进 `probe_deps` 并随安装脚本释放，用 `--target` 装到用户目录。原版证明了纯 Python 包自带是可行的，这条风险最低。

### 2.2 非 ASCII 路径是「静默白模」的根因（P0）

原版注释（`core/model_loader.py:161`）：

> 3ds Max 的 FBX 导入器（C++ FBX SDK）在非 ASCII 路径下无法解开内嵌贴图（`<model>.fbm`），会静默丢掉贴图。

所以它在 `set_cache_dir()` 和文件选择框两处拦截（`panel.py:648`）。我们的现状：

- 旧链路有守卫：`service.py:17`（数据根目录必须 ASCII）、`artifacts.py:106`（单文件 ASCII 名）
- **新的 Web 链路没有**：`max_link.unpack_if_zip()` 解包到 `resolve_data_root()/studio_tasks/...`，一旦插件装在 `E:\AI插件\...` 这类路径下，导入就是白模，且不会报错

建议：解包目录永远是 ASCII —— 优先 `%LOCALAPPDATA%\TripoMaxAI\imports\<job>`；若它本身非 ASCII（少见的纯中文用户名），明确报错并给出可操作提示，而不是继续导入。

### 2.3 导入后不能立即删缓存（P0 的「不要做什么」）

原版（`model_loader.py:295`）：

> 导入 FBX 时 Max 会把内嵌贴图解到 `<model>.fbm/`，如果导入后立刻删缓存，场景仍引用这些文件 → 模型变白模。清理只能用户手动点「Clean cache」。

我们已经在 `max_link.unpack_if_zip` 的 docstring 写了这条，代码也不删。**要做的是把它变成测试约束**：禁止对 `studio_tasks/**/downloads/**` 做自动清理；将来加「清理缓存」按钮时必须排除当前场景正在引用的目录。

### 2.4 句柄快照隔离新对象（已对齐，且我们更好）

原版用 `existing_handles = {rt.getHandleByAnim(n) for n in rt.objects}` 前后差集判断新增节点。我们在 `host.py:198-221` 做了同样的事，**并且多了失败回滚**（删掉本次新增对象、恢复原选择），比原版强。这条不用改。

### 2.5 PBR 贴图补挂（已对齐）

原版 `_apply_pbr_textures`：扫描 `<stem>.fbm/` 与同级目录，按文件名关键字识别 normal/roughness/metallic/ao/basecolor，把 `StandardMaterial` 升级为 `PhysicalMaterial` 再挂贴图。我们直接复用 vendored 副本（`host.py:212`），无重复实现。

注意：我们最近一次真实导出包的 zip 里只有 `Color.jpg`（无 normal/rough），补挂逻辑基本空转。如果以后导出带 PBR 通道，这条才会真正生效——**建议在 M3b 后补一次「带贴图模型」的真机导入验收**。

### 2.6 安装/重装的三条硬规矩（已对齐）

原版 `install.ms`：
- 重装前先 `unregister()`（不停旧实例会锁文件）
- 复制前 `deleteFile` 目标文件（覆盖式复制会失败）
- 复制后 **驱逐 `sys.modules`**：`[k for k in sys.modules if k == 'Pkg' or k.startswith('Pkg.')]`
- 用 MAXScript 原生 `copyFile`/`makeDir`，**因为 Max 2027 禁用了 `HiddenDOSCommand`/`xcopy`**

我们 `install.py` 全部具备（`shutil.copytree(ignore=__pycache__)`、`sys.modules` 驱逐、`.ms` 引导 `.py` loader、备份）。唯一提示：`prune_web_dist.py` 用 `SHFileOperationW` 是对的，别改回 shell 删除。

### 2.7 Max 版本矩阵与菜单双后端（P1）

原版 `utils/version_compat.py`：

```
24000=2022, 25000=2023, 26000=2024, 27000=2025, 28000=2026, 29000=2027
2022–2024 → menuMan + PySide2
2025+     → CuiMenuMgr（#cuiRegisterMenus 回调）+ PySide6
2026+     → CreateMacroScriptAction；否则 CreateAction(表 id 647394)
```

两个反直觉点：

1. **Max 2025+ 的 `menuMan` 是「静默 stub」**——调用不报错，但菜单不出现。所以「版本未知时优先试 CUI，失败再退回 menuMan」（`version_compat.use_cui_menus()`）。
2. **CUI 菜单只能在 `#cuiRegisterMenus` 回调里创建**，不能在普通脚本里创建；回调注册后要主动 `LoadConfiguration` 触发一次，否则要等 Max 重启。

我们的现状：`menu_persistence.py` 是 **menuMan only + `.mnux` 持久化**，`bootstrap._qt_core()` 已经优先 PySide6。所以 Max 2025/2026 上大概率「插件注册成功、菜单不见」。
建议：要么补 CUI 分支（照抄原版 `_setup_menu_cui` 的骨架），要么在 `host.py` 把版本上限写死为 2024 并在安装时明确拒绝——**不能保持现在的「能装、但不提示」**。

### 2.8 端口占用要能自愈、要看得见（P1）

原版 `ws_server._main()`：绑定失败（WSAEADDRINUSE 10048）→ 每 3 秒重试，UI 显示 `port_in_use`，一旦绑定成功立刻 `set_server_error("")` 清掉旧错误。

我们 CDP 9223 的现状：`cdp_port_busy` 有中文文案，但**没有重试、没有「谁占着」的线索**。典型场景是两个 Max 实例：第二个实例要么连到第一个的 Edge（会话共享，看似能用），要么端口被非 Edge 进程占用（直接失败）。建议至少给出可操作出口：「重试 / 关闭其它 Max 实例 / 改端口」。

### 2.9 线程铁律：pymxs 连 `getDir()` 都不许离开主线程（已对齐，值得写进规矩）

原版注释（`model_loader.py:42`）明确写着：WS 后台线程调 `rt.getDir()` 会失败并**静默回退到系统临时目录**，于是「用户配置的缓存目录被忽略」。它的解法是 `prime_dir_cache()` 在 `register()`（主线程）里预热并记忆。

我们已有同等规则（pymxs 只在主线程），但值得补充：**任何 pymxs 派生值（目录、单位、版本）都应在主线程预热后缓存**，而不是每次现取。`resolve_data_root()` 目前用的是 QSettings，不碰 pymxs，安全。

### 2.11 后台标签页会被冻结（本项目实测补充，原版只解决了「节流」）

原版给隐藏的浏览器加 `ANTI_THROTTLE_FLAGS`（禁后台定时器节流、禁渲染进程降级），
并用 30s 心跳判断客户端是否还活着。我们在真机上发现：**即使这些参数都在，
隐藏窗口里的标签页仍会被 Chromium 冻结（Page Lifecycle frozen）**。

冻结态的特征非常坑：

| 检测方式 | 冻结时的结果 |
|---|---|
| `Runtime.evaluate("1+1")` 同步求值 | **正常返回**（所以健康检查全绿） |
| `Runtime.evaluate` 里 `setTimeout` 50ms | **永不回调**（socket 超时） |
| 页面内 `$request(...)` 拉资产接口 | **Promise 永不 settle** |
| 界面表现 | 「Studio 页面未就绪 / studio 不可用」这类假阴性 |

实测解法（`studio_browser_transport._ensure_active`）：

```python
Page.setWebLifecycleState({"state": "active"})   # 不需要显示窗口，毫秒级
# 再用一个 0ms 定时器探针确认异步任务真的在跑；不通就 3s 内快速失败
```

验证记录：手动 `setWebLifecycleState('frozen')` 冻结页面后，`WorkerBridge.call('assets.list')`
仍返回 43 条资产；冻结期间 setTimeout 探针 35s 超时，解冻后 58ms 返回。

顺带解释了两次「页面看起来正常但功能全挂」的现场，包括登录门误判 manual 的深层原因。

### 2.12 路径穿越与文件名规范（我们更严，保持）
原版：`Path(str(file_id)).name`，且 `safe_id in ("", ".", "..")` 时回退 uuid；扩展名按 `fileType` **追加**而不是 `with_suffix`（模型名可能带点/空格，`with_suffix` 会截断）。

我们：`safe_relative` + 重复路径检测 + 符号链接拒绝 + 单文件/总量/条目数三重上限，更严。唯一可借的是「扩展名追加而非替换」这条思路——目前 `unpack_if_zip` 不重命名文件，无此问题。

---

## 3. 明确不要照抄的部分

| 原版做法 | 问题 | 我们的做法 |
|---|---|---|
| 分块上传后在内存里 `chunks` 字典 + `result += chunk` 拼接 | 2GB 包峰值内存翻倍，且二次拷贝 O(n²) 风险 | HTTP 直连 CDN，1MB 流式落盘 |
| 日志只有 `StreamHandler`（DEBUG），无持久化 | 用户报障时没有任何现场 | 状态文件 + `recentJobErrors` + `lastProgress` |
| 大量 `except Exception: pass`（`_swallow`） | 静默失败，排查全靠猜 | 错误码映射 + 真实原因透传（今天刚修过 `from None` 吞异常） |
| ZIP 直接 `extractall` | 无 zip-slip / 压缩炸弹防护 | `safe_relative` + 三类上限 |
| 端口写死 60630，新连接直接踢掉旧连接 | 双开 Max 会互踢 | 9223 共享但有「替换」隐患，需文档化 |
| UI 用 `font-size: px` + 每 tick repolish | Max HiDPI 下文字发虚（原版自己踩过，注释里写了） | 新面板是 WebView，无关；legacy Qt 面板可借鉴其 `_app_font` + `PreferFullHinting` |

---

## 4. 同一个坑，两边都踩过

| 症状 | 原版根因 | 我们的对应经历 |
|---|---|---|
| 模型导入后是白模 | 非 ASCII 路径下 FBX SDK 解不开贴图 | 尚未遇到（数据目录正好是 ASCII），**属于潜伏风险** |
| 面板显示「已连接」但实际没连上 | WS 端口被占用后 `server_error` 没清 / 心跳失效 | M0 的 `E_BRIDGE_MISSING`（徽章绿但桥死）、R-01 重绑幂等 |
| 后台线程做的事「看起来没执行」 | 从 asyncio 线程调 `QTimer.singleShot` 永远不触发 | 跨线程必须 Signal→QueuedConnection，`eval_js` 只能在主线程 |
| 关闭面板后端口仍被占 | 线程未 join 就重启 | oneshot 进程模型天然回避，但常驻化后要重新设计 |
| 用户机器上功能整体不可用 | 依赖没自带（pip 装不上） | `websocket-client` 缺失 → 才催生了外部解释器方案 |

---

## 5. 建议行动（按风险/成本排序）

### P0（先做，低风险）

1. **Web 导入链路补 ASCII 守卫**：`unpack_if_zip` / `import_model` 检测目标路径 `isascii()`，非 ASCII 时改解到 `%LOCALAPPDATA%\TripoMaxAI\imports\<job>`；该路径也非 ASCII 才报错。配套：`allowed_roots()` 加上这个目录。验证：单测 + 把 `TRIPOMAXAI_DATA_ROOT` 指到中文目录跑一次导入探针。
2. **依赖分发定案**：二选一 ——（A）把 `websocket-client` vendored 进随包目录并由安装脚本释放；（B）试验 Max 内用 `upstream_bridge/lib/websockets` 直连 CDP，去掉外部解释器。建议先做 A（零架构变更），B 作为 M4 的性能/部署优化。

### P1（M3b 之后）

3. **Max 2025+ 菜单**：补 CUI 分支，或显式版本上限 + 安装期明确提示。当前状态是「能装、无菜单、无提示」，最坏的一种。
4. **CDP 端口占用出口**：面板给「重试/关闭其它 Max 实例/改端口」；错误文案带上占用者线索（`Get-NetTCPConnection` 的 ProcessId 映射到进程名）。

### P2（有真机样本再做）

5. **导入单位校验**：原版固定 `ConvertUnit=cm`，我们没设（`host.py:203`）。Tripo 的 `fbx_preset: 3dsmax` 可能已是 cm，**先用一条导出资产量包围盒**再决定是否加，不要盲改。
6. **带 PBR 通道的模型**做一次真机导入验收，确认 `_apply_pbr_textures` 真的生效（最近那次导出包只有 Color.jpg）。
7. legacy Qt 面板（账号页等）套用原版 `_app_font` + `PreferFullHinting` + 颜色缓存，解决 HiDPI 发虚。

---

## 6. 关键代码坐标（便于回查）

| 主题 | 原版位置 |
|---|---|
| vendored websockets 用法 | `core/ws_server.py:18-19`、`lib/websockets/` |
| 端口占用重试 | `core/ws_server.py:151-220` |
| 心跳与连接替换 | `core/ws_server.py:244-256, 385-420` |
| 主线程导入队列 | `core/task.py:190-241` |
| 非 ASCII 路径禁令 | `core/model_loader.py:161-166`、`ui/panel.py:648-652` |
| `.fbm` 不能删 | `core/model_loader.py:295-301` |
| 句柄快照 + PBR 补挂 | `core/model_loader.py:349-374, 534-599` |
| 版本矩阵 | `utils/version_compat.py:1-71` |
| CUI 菜单 | `ui/panel.py:765-843` |
| 安装期模块驱逐 | `install.ms:152-179` |
| 跨线程状态通知 | `core/status_manager.py:32-122` |

---

*本报告基于静态代码阅读 + 与本项目现有实现的逐项对照；标注 P0/P1 的条目均可独立落地，不阻塞 M3b。*
