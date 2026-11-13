# 导出模型到 3ds Max 工程：两条通道的机制与取舍

本文回答「小窗口里的『导出模型』是怎么把模型放进 Max 工程的，以及插件如何接管这件事」。
结论基于 2026-11-13 的**只读**采样：CDP 读取官网页面与小窗口 DOM、读取官网公开 JS chunk、
阅读项目内原版 Bridge 源码。没有点击导出按钮、没有创建任何导出任务、没有主动连接 60630、
没有修改 Max 场景。证据见 [只读记录](../verification/export-to-max-readonly-0.6.2.json)。

## 一、先厘清"导出"这个词

这里的"导出"指**把 Studio 的模型放进当前 3ds Max 场景**，不是从 Max 导出文件。
官网 ASSETS 面板里的按钮文字正是「导出」，点击会消耗 `Credits.Export` 额度。
插件侧对应动作叫「发送到 Max / 导出当前模型到 Max」。

## 二、小窗口到底是什么

那个 264×606 左右的深色窗口是官网 `DCCBridgeAssets` 组件的弹出窗口：
CDP 目标为 `about:blank`、`hasOpener=true`、HTML 约 42 KB、**0 个 `<script>`**——
它只是被主页面 Vue 应用注入/挂载的 DOM 壳，全部逻辑在主页面里。

实测窗口内容：`3ds Max 1.0.2 已连接 / ASSETS / 精选 / 我的资产 / LOG /
Protocol Version: 1.0.0 / Plugin Version: 1.0.2 / DCC Version: 26000 /
3dsMax connected / Connection success / 积分: 1105`。

ASSETS 面板里每项有一个「导出」按钮：`button.group ... bg-yellow-1`，
文字放在 `p.text-2.5 hidden group-hover:block` 里（**鼠标悬停才显示**），
本次采样到 20 个。这就是用户看到的"小窗口的导出模型"。

## 三、官网通道的完整协议（A 路）

官网公开 chunk `_nuxt/mzvvSiEk.js` 中的 `dcc-bridge-store`（`Le=It(...)`）可以完整还原：

1. **连接**：顶部「发送至 3D 软件」Popover 里每个 DCC 项前有 `button[role="switch"]`。
   选中 `3ds_max` 时执行 `F(C)`：从 `Pt` 配置表取端口 `{key:'3ds_max', port:60630,
   format:FBX, fbx_preset:'3dsMax', texturePackaging:'embedded', version:'v1.0.2'}`，
   设 `u.value='ws://localhost:60630'` 并打开 WebSocket（`immediate:false,
   autoReconnect:false`，心跳 5 s）。握手 `{type:'handshake',
   payload:{clientName:'Tripo Studio', protocolVersion:'1.1.0'}}`。
2. **前置检查**：`Z(C,L,S)`（SendFile）要求 `S===l.value && E.value==='OPEN'`，
   否则提示「请先点击顶部菜单栏打开 DCC Bridge 插件连接」；若已有传输任务则
   「模型传输中，请稍后再试」。事件参数带 `params.project_id / name / format /
   texture_packaging` 与 `detail`（资产详情）。
3. **创建导出**：`const K=await t(V)` → 调用官网自己的 `$request` 导出接口，
   返回 `{type:'blob', data}` 或 `{type:'url', url}`。
4. **下载**：`B(url)` → `fetch` 读取响应流（按 `Content-Length` 报进度），得到 Blob。
5. **分块**：固定 `partSize = 5*1024*1024 = 5242880` 字节（5 MB）。
6. **推送**：每块组装成
   `new Blob([JSON.stringify({type:'file_transfer', payload:{chunkIndex, chunkSize,
   chunkTotal, fileId, fileName, fileType}}), chunk.data])` 通过 WebSocket 发出；
   收到 `file_transfer_ack.success` 才发下一块，失败按 `fileIndex` 重发。
7. **Max 侧接收**：`upstream_bridge/core/ws_server.py::_handle_file_transfer_blob`
   按 `fileId` 累积分块 → `_finalize_transfer` 组装并写入 cache 目录 →
   `on_file_ready(file_path, file_type, file_name, notify_cb)`。
8. **入队与导入**：`core/task.py::TaskManager._on_file_ready` 只做 `queue.put()`；
   QTimer 每 500 ms 在主线程 `_poll` → `_run_import` →
   `core/model_loader.py::ModelImporter.import_model()` →
   `rt.importFile(path, noPrompt, using=FBXIMP)`（FBX）/ `ObjImp` / `STLImp`。
   ZIP 会先解压并优先取 fbx > obj > stl，随后自动补 PBR 贴图。
9. **回执**：`import_complete` → 小窗口显示 "Model loaded in DCC"。

> `ws_server.handle()` 明确**只保留一个活动 WebSocket 客户端**，新连接会关闭旧连接；
> 关掉小窗口即页面销毁 → WS 关闭 → 状态回到 `listening`。这是上一轮"关窗口链接功能就断"的原因。

## 四、插件通道（B 路，本版使用）

插件不需要小窗口，也不需要 60630 处于已连接状态。它在第 3~6 步走自己的路，
但**第 7~8 步与原版完全共用同一份代码**：

| 步骤 | 插件实现 |
|---|---|
| 取目标资产 | 资产树选中的 `project_id`，或新增的「导出当前模型到 Max」——用固定只读 JS 从官网当前工作台 URL（`/workspace/<module>/<uuid>`）提取项目 ID |
| 创建导出 | `studio_text_workflow.export_asset()` → `asset.export`，body 含 `format:'fbx'`、`fbx_preset:'3dsmax'`，与官网同一套 `/v2/studio/operation/export` 接口面 |
| 轮询 / 下载 | `asset.query`（8 s）/ `asset.download`，插件自己下载并校验 ZIP/FBX 文件头，超 2 GB 拒写，签名地址不落盘 |
| 交给 Max | `bridge.py::BridgeAdapter.import_local_result()` → **直接调用 `TaskManager._on_file_ready()`** 入队 |
| 导入场景 | 同一个 `QTimer._poll` → `ModelImporter.import_model()` → `rt.importFile(...)` |

也就是说：B 路把「官网 WS 分块传输 + 小窗口 + 60630 连接」整段替换成
「本地文件直接塞进原版 importer 队列」，**终点是同一个导入器、同一个 Max 场景**。
`BridgeAdapter.connect()` 优先复用已安装的原版 Bridge（`Tripo3d_3dsMax_Bridge`），
只有找不到时才用项目内 `upstream_bridge`，不会另起第二个 60630 服务。

### 两条通道对比

| | A 官网小窗口 | B 插件本地导入 |
|---|---|---|
| 需要小窗口保持开启 | **是** | 否 |
| 需要 60630 处于 connected | **是**（`E.value==='OPEN'`） | 否（只需 importer 的 QTimer 在跑） |
| 传输方式 | WebSocket 5 MB 分块 | 本地文件路径入队 |
| 导出额度 | 消耗 `Credits.Export` | 同样创建一次真实导出，也会消耗额度 |
| 资产来源 | ASSETS 面板「精选 / 我的资产」 | 插件资产列表 / 官网当前模型页 |
| 失败可诊断性 | 小窗口 LOG | 插件状态栏 + 导入队列状态 |
| 稳定性 | 依赖官网 DOM、tab 状态、WS 连接 | 依赖本地文件与 importer |

## 五、为什么插件不去点小窗口里那个「导出」按钮

技术上可以在弹窗的 CDP 目标上执行固定 JS 点击，但本版**没有实现**，原因有三：

1. **每次点击都是真实付费动作**（按钮旁显示 `Credits.Export`），不该由插件静默触发。
2. **无法可靠定位目标资产**：实测 20 个导出按钮的卡片里没有任何 `project_id` /
   `data-id` 属性，只有封面图 URL 中含 UUID；"精选 / 我的资产" tab 还会改变列表。
   按索引点击很容易导出错模型。
3. **依赖链太长**：必须小窗口存在、WS 为 OPEN、且没有进行中的传输；官网改版即失效。

B 路用同一个 `ModelImporter` 达到同样结果，且不受上述任何一条约束。
若确实需要 A 路（例如要导出官网刚生成但尚未进入插件资产列表的模型），
应先在开着小窗口时采样卡片与项目的稳定对应关系，并保留逐次显式确认。

## 六、本版新增的入口

Studio 页新增「**导出当前模型到 Max**」按钮，用于覆盖"官网正在看某个模型，
插件里一键送进 Max"的场景：

1. 在独立 Edge 的官网里打开某个模型工作台页（如 `/workspace/rigging/<uuid>`）。
2. 插件 Studio 页点「导出当前模型到 Max」。
3. 插件只读读取该页 URL 得到项目 ID → **二次确认**（明确提示会创建真实导出、可能计费）
   → 走 B 路全流程。

固定 JS 不调用 `$request`、不读取 Cookie/Token、不点击任何网页按钮、不接受外部表达式，
并用 `_id()` 校验项目 ID 为 ASCII 字母数字/`_-`。仅国内 Studio + 独立 Edge 会话可用；
国际区按钮禁用。

## 七、明确未验证的边界

- 真实点击「导出当前模型到 Max」后的导出任务、下载文件、以及 `rt.importFile()`
  在 Max 场景中的结果，**全部未在 Max 与真实云端运行验收**；加入队列不等于导入成功。
- Qt 事件循环下 `QTimer.singleShot` 触发的二次确认与后续 `_request` 时序未实测。
- 官网若给工作台 URL 增加语言前缀或其他路径形态，固定 JS 已有 `/zh/`、`/en/`
  兼容，但未覆盖所有可能变体。
- 官网 A 路的实际导出接口响应（`{type:'url'|'blob'}`）未做登录态采样。
- 本轮全程未点击任何导出按钮、未连接 60630、未改动 Max 场景。
