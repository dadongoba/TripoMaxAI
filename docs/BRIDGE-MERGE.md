# 单一插件融合：TripoMaxAI 接管 Tripo Bridge

> 状态：**代码已完成、离线校验通过；3ds Max 真机接管尚未验收**。
> 版本 0.6.2。证据：[离线自检查记录](../verification/bridge-merge-static-0.6.2.json)。
> 运行说明：[RUNNING.md](../RUNNING.md)。

## 1. 为什么合并

融合前 3ds Max 里同时存在两套插件：

| | TripoMaxAI | 独立 Tripo Bridge |
|---|---|---|
| 包目录 | `userScripts/tripo_max_ai` | `userScripts/Tripo3d_3dsMax_Bridge` |
| startup | `tripo_max_ai_loader.py` | `tripo_bridge_loader.py` |
| 菜单 / 宏 | `TripoMaxAI` | `Tripo Bridge` / `OpenBridge` |
| 60630 服务 | 包内 `upstream_bridge` 副本可启动 | 自己启动 |
| 面板 | 主 AI 面板 | Bridge 状态 / 设置面板 |

问题：

1. `BridgeAdapter.connect()` 原先**优先 import 独立插件**，找不到才用包内副本 —— 这让 TripoMaxAI 事实上依赖第二个插件，删掉旧插件就断链。
2. 两套代码都监听 `127.0.0.1:60630`，同时启动会抢占端口；官网「发送至 3D 软件 → 3ds Max」Bridge 小窗口只允许一个 WebSocket 客户端。
3. 两套菜单、两个 dock 面板、两个 startup loader，用户需要判断「该装哪个、该卸哪个」。

用户要求：「现在 Tripo Bridge 与 TripoMaxAI 是两个插件，将他们合成一个插件；可以将前者融合进后者」以及「再帮我把旧的卸载了」。

## 2. 融合后的所有权

```
3ds Max 启动
   └─ startup/tripo_max_ai_loader.py
        └─ tripo_max_ai.register()
             ├─ bootstrap._start_proxy()          进程级可选代理
             ├─ bootstrap._start_bridge()  ──────┐
             │    ├─ legacy_bridge.quiesce_legacy_runtime()  （旧模块若仍在，先停）
             │    └─ upstream_bridge.register(show_panel=False, register_menu=True)
             │         └─ WS 127.0.0.1:60630 + importer 队列 + 单一菜单 TripoMaxAI
             └─ 主 AI 面板
```

- **唯一插件包**：`userScripts/tripo_max_ai`（内含 `upstream_bridge/`）。
- **唯一 60630 服务**：`tripo_max_ai.bootstrap` 拥有生命周期；`BridgeAdapter.close()` 只丢引用，不再停服务。
- **唯一菜单**：`TripoMaxAI`；宏 `OpenTripoMaxAI` 指向 `tripo_max_ai.bootstrap.show_panel()`，重新打开主面板。
- Bridge 状态 / 设置面板仍可按需打开（`BridgeAdapter.show_bridge_panel()`），但 `register_menu=False`，不会再建第二套菜单。
- `upstream_bridge.install.ms` / `uninstall.ms` 已改为**惰性提示桩**，并从分发包白名单排除，杜绝误装第二个插件。

## 3. 安装时自动接管（`install.ms` + `install.py`）

顺序是硬要求 —— 旧服务不先释放 60630，新服务绑定会失败：

1. 备份本次 TripoMaxAI 旧文件到 `TripoMaxAI_backups/<stamp>/`，复制新源码。
2. `_retire_standalone_bridge()` 加载与插件包无关的纯标准库模块 `legacy_bridge.py`：
   - 只对**已在 `sys.modules` 中**的旧模块调用 `unregister()`（不主动 import，避免复活旧插件）；
   - `wait_port_free(60630)` 有界等待端口释放；
   - 用内置 panel 的 `_remove_menu()` 清掉旧的 `Tripo Bridge` 菜单与残留的 `TripoMaxAI` 菜单；
   - 驱逐 `Tripo3d_3dsMax_Bridge*` 的模块缓存；
   - 备份旧 `tripo_bridge_loader.py` 与 `Tripo Bridge-OpenBridge.mcr`，写入带 `TripoMaxAI merged bridge` 标记的惰性桩；
   - 结果写入 `TripoMaxAI_data/bridge_merge.json`，并附到 `installation.json` 的 `bridgeMerge` 字段。
3. 然后才 `plugin.register(...)` → 内置服务绑定 60630、重建唯一菜单。

**停用是幂等的**：重复安装会识别桩标记，跳过已停用文件，不会把桩当成原始文件备份。
**整个过程不删除旧插件文件**，便于回滚。

## 4. 彻底卸载旧插件

`uninstall_legacy_bridge.ms` + `uninstall_legacy_bridge.py`（项目根目录，两者必须同目录）：

- 在 3ds Max 内 Scripting → Run Script 运行，或拖入视口；先弹确认框。
- `legacy_bridge.uninstall()` 的执行顺序：
  1. 停止已在内存中的旧运行时、等待 60630 释放；
  2. 只移除名为 `Tripo Bridge` 的旧菜单（`_remove_menu_legacy(..., names=("Tripo Bridge",))`），**保留** `TripoMaxAI` 菜单；
  3. 驱逐旧模块缓存；
  4. 把旧插件整个目录、旧 loader、旧宏复制到 `TripoMaxAI_data/legacy_bridge_backup/<stamp>/`；
  5. 仅删除**备份成功**的路径；备份失败的路径会记录错误并跳过删除；
  6. 报告写入 `TripoMaxAI_data/legacy_uninstall_report.json`。
- 不触碰 `tripo_max_ai`、`tripo_max_ai_loader.py`、`TripoMaxAI_data` 或新菜单 / 新宏。

> 若卸载时 3ds Max 仍占用旧包目录，删除可能失败；此时报告会列出失败项，重启 Max 后再运行一次即可。

## 5. 两条导入链路保持不变

| 链路 | 触发 | 是否经过 60630 |
|---|---|---|
| 官网 Bridge 小窗口 | Studio「连接 3ds Max」→ 官网 ASSETS 窗口 → WebSocket → `ModelImporter` | 是（内置服务） |
| 插件本地导出 | 「发送到 Max」/「导出当前模型到 Max」→ `BridgeAdapter.import_local_result()` → `_on_file_ready()` | 否 |

融合只换掉「谁启动 60630」，不改协议、分块大小、importer 队列或计费边界。详见 [导出到 Max 工程](STUDIO-EXPORT-TO-MAX.md) 与 [Bridge 连接](STUDIO-BRIDGE-CONNECT.md)。

## 6. 回滚

- 只做了安装时的停用：`TripoMaxAI_data/legacy_bridge_backup/<stamp>/` 内有原始 loader 与宏，复制回去即可恢复旧插件（同时需停用内置服务，否则端口冲突）。
- 已运行一键卸载：备份目录含旧插件完整目录（排除 `__pycache__` / `*.pyc`），复制回 `userScripts/Tripo3d_3dsMax_Bridge` 并恢复 loader / 宏即可。

## 7. 验收边界与待办

离线证据：`scripts/verify_bridge_merge.py`、`tests/test_bridge_merge.py`、`compileall`、`verify_project.py`、包完整性校验。这些**不启动 3ds Max、不联网、不碰 60630、不提交任何付费任务**。

真机仍需人工确认：

1. 重启 Max 后只有 `tripo_max_ai` 一个插件目录、一个 `TripoMaxAI` 菜单；`Tripo Bridge` 菜单消失。
2. `127.0.0.1:60630` 只有一个监听者，且属于 Max 进程内的内置服务（不是独立插件）。
3. 官网 Bridge 小窗口能显示「已连接」，分块文件传输与 `ModelImporter` 入队正常。
4. 「发送到 Max」「导出当前模型到 Max」仍能把文件交给 importer 队列并在场景中导入。
5. `OpenTripoMaxAI` 宏能重新打开主面板。
6. 后台 Studio 会话（Edge 默认）不受融合影响。
7. **菜单长驻**：重启 Max 后顶部只有一个 `TripoMaxAI` 菜单，旧的 `Tripo Bridge` 菜单不再出现；点击菜单能重新打开主面板。

## 8. 菜单持久化（为什么旧菜单长驻、新菜单不行）

3ds Max 2022–2024 用 legacy `menuMan`，主菜单栏保存在用户目录的 `.mnux` 里。本机实测：

| | 旧独立插件 | 融合前 TripoMaxAI |
|---|---|---|
| 菜单 | 已写入 `en-US/UI/MaxStartUI.mnux`（`<Menu title="Tripo Bridge">`） | 仅 `createMenu()` + `updateMenuBar()`，**内存级**，从不 `saveMenuFile()` |
| 宏 | 磁盘 `usermacros/Tripo Bridge-OpenBridge.mcr` | `rt.macros.new()` 运行时注册，`usermacros` 里没有对应文件 |
| 结果 | Max 启动读配置即有，与插件是否加载成功无关 | startup loader 链路断一步就静默消失，且菜单项没有可指向的磁盘宏 |

更糟的是 `panel.unregister()` 会**无条件**清掉 `TripoMaxAI` 和 `Tripo Bridge` 两个菜单，而安装顺序是「先 `unregister()` → 再 `register()`」；`_setup_menu_legacy()` 里 `unRegisterMenu("Tripo Bridge")` 又只清内存、不动磁盘，所以旧菜单每次重启都会复活。

修复（`src/tripo_max_ai/menu_persistence.py`，标准库、通过 `rt` 注入、可离线测试）：

1. 用官方 API `menuMan.getMenuFile()` 取当前激活菜单文件，`menuMan.saveMenuFile(file)` 把「有 `TripoMaxAI`、无 `Tripo Bridge`」的菜单栏写回磁盘。
2. **覆盖前先备份**原 `.mnux` 到 `TripoMaxAI_data/menu_backups/<stamp>/`；路径解析不了或备份失败则 fail-closed 不写入，退回纯内存菜单。
3. 把宏写成磁盘 `TripoMaxAI-OpenTripoMaxAI.mcr`，action id `OpenTripoMaxAI\`TripoMaxAI` 与菜单项一致。
4. 重复 `register()` 时复用已有菜单，不往主菜单栏重复添加 submenu item。
5. 保存后读回 `.mnux` 验证：新菜单必须在、旧菜单必须不在，否则报告为失败。

`install.ms` 同时补回旧一键安装脚本的可见反馈（成功 / 失败弹窗），`installation.json` 增加只读复核字段 `menu`。2025+ 的 CUI 路径不在本次范围，未实测。

离线证据：[菜单持久化自检查](../verification/menu-persistence-static-0.6.2.json)。真机边界：Max 是否在退出时再次覆盖 `.mnux`、菜单点击是否真的打开主面板，仍需用户重启一次确认。

### 8.1 重启后菜单点击报 `ModuleNotFoundError`（2026-11-14 修复）

现象：装完并重启 Max，点击已落盘的 `TripoMaxAI` 菜单，弹出
`ModuleNotFoundError: No module named 'tripo_max_ai'`，位置
`usermacros/TripoMaxAI-OpenTripoMaxAI.mcr:6`。

根因（Autodesk 官方 MAXScript 文档 *Creating Startup Scripts*）：**3ds Max 会忽略 startup 目录里的 `.py` 文件**，只执行 `.ms`。旧插件与融合版都只放了 `tripo_max_ai_loader.py`，所以重启后 `sys.path` 从未被植入、`register()` 从未运行；而菜单已写进 `.mnux`、宏已落盘，菜单项一点就执行 `python.execute "import tripo_max_ai..."`，必然找不到模块。「菜单长驻」与「插件能启动」是两件独立的事，磁盘菜单恰好把这条断链提前暴露出来。

修复：

1. 新增 `TripoMaxAI_startup.ms`（MAXScript 启动桥）与 loader 同目录，用 `python.ExecuteFile` 调 `tripo_max_ai_loader.py`；`menu_persistence.ensure_startup_bridge()` 幂等写入，覆盖前备份旧版本。
2. 新增 `tripo_max_ai/launcher.py` 作为宏的唯一入口：从自身位置推导 `userScripts`、自行 `sys.path.insert()`；若面板尚未注册（启动桥没跑），就地 `tripo_max_ai.register(..., show=True)` 再显示，避免「菜单点了没反应」。
3. 磁盘 `.mcr` 与运行时 `macros.new()` 的宏体统一为 `python.ExecuteFile ((getDir #userScripts) + "/tripo_max_ai/launcher.py")`，不再有任何裸 `import tripo_max_ai`。
4. loader / launcher 分别写 `startup_status.json` / `launcher_status.json`（`ok` / `detail` / `sysPathReady` / 时间），无需 GUI 即可核对重启结果。
5. `hotfix.ms` 让当前已开的 Max 会话免重启生效：执行 launcher 后 `register()` 会刷新内存里的宏定义。

验收口径：重启后 `TripoMaxAI_data/startup_status.json` 出现 `ok:true`、60630 仍由唯一的 Max 进程监听、点击菜单能打开主面板，才算通过。

## 9. 单一面板与登录后自动连接

融合遗留的第二个 UI 在本版收尾：`ui/bridge_page.py` 通过 `upstream_bridge.ui.panel.embedded_content()` 取走导入服务的真实内容 widget，放进主面板第三个页签「导入服务」；`bootstrap._start_bridge()` 传 `embed_panel=True`，上游 `panel.register(attach=False)` 不再把 QDockWidget 挂到 Max 主窗口。两个旧弹窗按钮与 `BridgeAdapter.show_bridge_panel()` 统一改为 `open_bridge_page()`。菜单、宏、60630 生命周期完全不变。

连接侧新增 `bridge_autoconnect.py` 纯状态机 + `StudioSessionWidget` 的看门狗：**武装条件只有登录 / 会话就绪**，成功后自动请求一次官网 DCC 开关，失败退避重连，断联立即重试，认证失效停止；60630 掉线则本地幂等自愈。不主动启动浏览器、不登录、不提交任何任务，可在会话设置中关闭。

设计细节：[单一面板与自动连接](SINGLE-PANEL-AUTOCONNECT.md)；离线证据：[自检查记录](../verification/single-panel-autoconnect-static-0.6.2.json)。真机仍需运行 `hotfix.ms` 或重启 Max 后验收。
