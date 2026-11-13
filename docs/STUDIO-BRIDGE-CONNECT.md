# 连接 3ds Max Bridge 窗口

## 那个小窗口是什么

在 Studio 工作台点「发送至 3D 软件」→ 打开 3ds Max 开关后，官网会弹出一个约 264×606 的独立 Edge 窗口，里面显示 `3ds Max 1.0.2 已连接`、ASSETS、LOG、积分。它不是网页 dialog，也不是 DevTools：

| 证据 | 值 |
|---|---|
| 窗口 | `Chrome_WidgetWin_1`，264×606，属于插件独立 Edge 进程 |
| CDP target | `type=page`，`url=about:blank`，`hasOpener=true` |
| 弹窗 DOM | 42,193 bytes，**0 个 `<script>`**，只有 5 个官网 CSS 与内联 `<style>` |
| 渲染方式 | 由打开它的主页面注入 DOM；交互与 WebSocket 逻辑留在主页面 |
| Bridge 连接 | `127.0.0.1:<随机端口> → 127.0.0.1:60630`，唯一 WebSocket 客户端，持有者是 Edge 渲染进程 |

按 F12 出现的 `DevTools - about:blank` 是附加到这个弹窗的调试前端，是另一个窗口，不承载连接。

## 官网的连接逻辑

公开前端 `_nuxt/mzvvSiEk.js` 中的 DCC 组件（minified）包含：

- 配置项：`{key:"3ds_max", label:"3ds Max", port:60630, version:"v1.0.2"}`；同一数组里还有 Blender / Unity / Maya 等，各自端口不同。
- 选择 DCC 时执行 `ws://localhost:<port>`、`useWebSocket(..., immediate:false, autoReconnect:false)`，心跳 5 秒 `ping`、`pongTimeout` 10 秒；`onConnected` 发 `handshake {clientName:"Tripo Studio", protocolVersion:"1.1.0"}`。
- `handshake_ack` 回来后把 `dccVersion` / `pluginVersion` / `protocolVersion` 写进 LOG；服务端 ack 的 `protocolVersion` 是 `1.0.0`，与 `upstream_bridge/core/ws_server.py` 一致。
- 关闭窗口走 `O() → D()` 关闭 WebSocket；`onDisconnected` 把开关状态置回 off。
- 菜单里每个 DCC 项前面是 `button[role="switch"]`（`aria-checked` 表示是否连接），后面的「安装」只是下载插件 zip，不建立连接。

服务端 `upstream_bridge/core/ws_server.py` 的 `handle()` 明确**只保留一个活动客户端**，新连接会关闭旧连接。因此插件绝不能自己再起一个 WebSocket 客户端，否则会把官网会话挤掉。

## 插件的做法

Studio 页新增「连接 3ds Max」按钮：

1. `studio_session.py` 发固定命令 `session.bridge_connect`（无参数、仅国内区）。
2. 外部会话进程 `studio_worker.py` 路由到 `StudioBrowserTransport.connect_bridge()`。
3. transport 先读本机 CDP `/json/list`，判断 `about:blank` 弹窗是否还在；据此决定是否需要重建。
4. 在**唯一的官网页面**执行固定 JS（`BRIDGE_CONNECT_JS`）：
   - 定位「发送至 3D 软件」按钮；菜单未展开时点开它；
   - 在菜单里定位含 `3ds Max` 的那一行及其 `role="switch"`；
   - 已开且弹窗存在 → 不点击，返回 `already_on`；
   - 未开 → 点一次开关，返回 `switched_on`；
   - 开关显示已开但弹窗已消失 → 关一次再开一次，返回 `recreated`。

固定 JS 不含 `$request`、`fetch`、`WebSocket`、`Cookie`、下载链接，也不接受外部传入的表达式或 URL；握手、弹窗、资产列表全部仍由官网自己完成。插件只是把用户要点的那个开关点了一下。

## 使用与恢复

- 点「连接 3ds Max」→ 官网弹出 Bridge 控制台 → 显示「已连接」即可发送模型。
- 不要关那个小窗口；要腾地方就最小化。关掉会断开 Bridge（不是断开插件的 Studio 读取会话）。
- 断开后再点一次按钮即可重建；不需要重启 Max 或插件，60630 服务端一直在监听。
- 仅适用于「独立 Edge + CDP 端口」的国内 Studio 会话；内嵌网页模式没有 CDP 目标，按钮会返回会话不可用。

## 验收边界

本轮对**真实页面**只做了零副作用的 dry-run 定位验证：固定 JS 成功找到 trigger、popover、3ds Max 行与开关，并读到 `aria-checked=true`；固定 JS 的安全词扫描通过。**没有实际点击**、没有新建或断开 Bridge 连接、没有启动 Max、没有提交任何付费任务。真实点击后官网是否弹窗、握手是否成功、Qt 事件循环下按钮是否可用，需要在 Max 中手动验收。

静态与只读证据记录在 `verification/bridge-connect-readonly-0.6.2.json`。
