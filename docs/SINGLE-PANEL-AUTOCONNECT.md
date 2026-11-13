# 单一面板与登录后自动连接（0.6.2）

## 1. 要解决的问题

融合那轮把 **服务** 并进了 TripoMaxAI，却把上游 Bridge 的 **UI** 留成了「按需弹出的独立 dock」：主面板里有两个按钮会调 `show_bridge_panel()` → `panel.register(show=True)` → 第二个 `QDockWidget`。结果是「一个插件、两个窗口、两个菜单入口观感」。

连接则分两层，用户看到的「还要手动点连接」是第二层：

| 层 | 归属 | 现状 |
|---|---|---|
| 本机 `127.0.0.1:60630` WebSocket 服务 | TripoMaxAI `bootstrap.register()` | 一直自动启动，无需点击 |
| 官网 Studio 页面「发送至 3D 软件 → 3ds Max」开关 | 官网网页 | 必须由页面侧点一次，网页才会连回 60630 |

因此「打开插件就自动连」不可能只靠插件侧完成；但可以在**登录/会话就绪之后**由插件替用户点那一下，并在断联后自动重试。

## 2. 单一面板的结构

```
TripoMaxAI（唯一 QDockWidget）
├── 顶部页签: Studio 模式 | API 模式 | 导入服务
├── Studio 模式  → StudioSessionWidget
├── API 模式     → 原有功能页 + StudioWidget
└── 导入服务     → ui/bridge_page.py → upstream_bridge.ui.panel.embedded_content()
```

- `bootstrap._start_bridge()` 传 `embed_panel=True`；`upstream_bridge.register()` 把它转成 `panel.register(attach=False)`，上游仍创建 shell（菜单、宏、`status.updated` 刷新槽的宿主），但**不再 `addDockWidget`**。
- `embedded_content()` 把 shell 的 `widget()` 取出并 reparent 到 `BridgePage` 的滚动区；shell 保活，状态刷新继续作用于同一批控件。
- 两个旧按钮（`StudioWidget`、`StudioSessionWidget`）以及兼容入口 `BridgeAdapter.show_bridge_panel()` 都改成 `open_bridge_page()`，只切页签。
- 嵌入失败时 `BridgePage` 退化为只读状态标签，**绝不弹第二个窗口**。
- `unregister()` 在嵌入模式下只回收空 shell，不动主面板拥有的内容 widget。

菜单、宏、`MaxStartUI.mnux` 持久化、60630 服务归属完全不变，见 [融合文档](BRIDGE-MERGE.md)。

## 3. 自动连接状态机

`src/tripo_max_ai/bridge_autoconnect.py` 是不依赖 Qt / Max 的纯策略，`StudioSessionWidget` 用一个单次 `QTimer` 驱动。

```text
[未武装] --login_ready()--> [尝试] --ok--> [等待 WS] --connected--> [已连接]
   ^                          |                |                       |
   |                          |--失败(瞬态)--> 退避 2/5/10/20/30s      |
   |                          |--认证/区域错误--> [停止, 提示重新登录]    |
   |                          |--20s 仍未连上--> 再检查一次(幂等)         |
   |                                                    |--掉线--> 立即重连
   +---------------------- login_lost() <--- 会话退出/换区/设置变更 ------+
```

触发 `login_ready()` 的事件（**唯一**能把 `armed` 置 True 的入口）：

- `assets.list` 成功（登录态最硬的证据）；
- `session.open` / `session.login` / `session.workspace` 成功且窗口已打开；
- 后台会话 `needsRevalidate` 时自动重读一次资产，成功后自动重新武装。

请求本身是 `session.bridge_connect` → 官网 DCC 开关；官网 JS 在开关已开时返回 `already_on`，**不会误关**，所以重复尝试是幂等的。

## 4. 硬边界

- **不主动启动浏览器**：看门狗只在 `_session_ready` 为真或外部会话进程已在运行时才发请求；插件启动、页面未登录时保持静默。
- **不登录、不提交任何生成 / 导出任务**，不触碰付费动作；`assets.list` 只是只读确认。
- **仅国内站 (`cn`)**：国际站只读会话不驱动官网开关。
- 认证 / 区域错误（`authentication_or_permission_required`、`wrong_region`、`session_unavailable`、`client_unavailable` 等）停止循环，等下一次登录重新武装，避免刷官网。
- 60630 掉线时只做本地幂等自愈（`BridgeAdapter.connect()` → `task.register()`/`manager.start()`），10 秒冷却，**不碰网页**。
- 会话设置 `studioSessionAutoBridge` 默认开、可关；「立即连接 3ds Max」按钮保留手动兜底。

## 5. 验收清单（真机，尚未完成）

1. 运行 `hotfix.ms` 或重启 Max 后，主面板只有**一个** dock，顶部出现「导入服务」页签，里面能看到状态 / 进度 / 缓存目录 / 日志。
2. 两个旧入口点击后切到该页签，Max 不再新增任何 dock 窗口。
3. 未登录时不出现任何自动连接请求；登录 / 打开 Studio 后状态标签从「等待登录」变为「准备尝试连接」，随后 60630 显示「已连接」。
4. 断开官网开关或关闭 Bridge 小窗口后，状态自动回到重试并最终恢复「已连接」。
5. 会话设置里关闭自动连接后，不再自动发请求；手动按钮仍可用。
6. 60630 唯一监听、后台会话不受影响、启动桥 / 菜单 / 宏仍按 [菜单持久化自检查](../verification/menu-persistence-static-0.6.2.json) 的口径成立。

离线证据：[单一面板与自动连接自检查](../verification/single-panel-autoconnect-static-0.6.2.json)（静态断言 + 状态机场景，61 项 / 0 错误）。
