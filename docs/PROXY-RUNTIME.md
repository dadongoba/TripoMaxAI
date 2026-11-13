# 可选本地代理运行时（TripoProxy）

`src/tripo_max_ai/proxy_runtime.py` 是 0.6.1 合入的**可选**组件：在本机启动一个 mihomo 内核，把插件与 Tripo 的 HTTP 请求经本地回环代理转发。**默认不启用**——没有订阅配置时插件完全沿用宿主原有网络，不启动内核、不改任何环境变量、不产生额外网络流量。

本文记录启用方式、进程边界与 0.6.2 的修复。结论来自源码、离线自检和本机只读连通性测试（含官方内核与真实订阅），**仍未在真实 3ds Max 中验收**。国际站实测见 [国际版 Studio 接入](STUDIO-INTL.md)。

## 启用与关闭

| 变量 / 文件 | 作用 |
|---|---|
| `TRIPOMAXAI_SUBSCRIPTION_URL` | 订阅链接。等同 bearer token，只从环境变量或下列配置文件读取，不写入源码 |
| `%LOCALAPPDATA%\TripoMaxAI\proxy.json` | 可选的本地配置，格式 `{"subscription_url": "..."}`；明文，**不要放进版本库、不要分享** |
| `TRIPOMAXAI_MIHOMO` | mihomo 内核路径；未设置时依次找 `src/tripo_max_ai/bin/mihomo.exe`、桌面 `tripo-proxy/bin`、PATH |
| `TRIPOMAXAI_PROXY_OFF=1` | 强制关闭，优先级高于订阅配置 |

配置文件在非 Windows 上是 `~/.config/tripomaxai/proxy.json`。找不到内核、订阅下载失败、配置非法时一律按直连运行，不阻断插件加载。

卸载插件（`unregister()`）会恢复环境变量、重建回原来的全局 opener、终止内核子进程并删除临时目录。

## 生命周期（0.6.2）

```
register()
  ├─ 后台 daemon 线程：拉订阅 → 生成配置 → 启动内核 → 等端口就绪
  │    （订阅超时 25s + 直连重试一次，最坏 50s，不占用 Max 主线程）
  └─ Max 主线程：QTimer 每 250ms 查询状态，内核就绪后完成进程级注入
       最多等 70s；超时则本轮按直连运行，不阻断插件
unregister() → 停止轮询 → 撤销注入 → 关闭内核
```

后台线程**只启动内核，不做全局注入**；对 `os.environ` 和全局 opener 的修改只在主线程完成，避免与主线程正在进行的 `urlopen()` / `build_opener()` 抢同一份全局状态。若启动过程中插件已被卸载，内核启动完毕会立即自行关闭，不留孤儿进程与残留注入。

`python -m tripo_max_ai.proxy_runtime --selftest` 可跑 15 项完全离线的自检（订阅解析、公告节点过滤、节点排序、配置收敛、HTTPS CONNECT 鉴权），不联网、不启动内核。

## 进程边界与已知副作用

注入是**进程级**的，不是插件沙箱内：

- 会写入 `HTTP_PROXY` / `HTTPS_PROXY` / `http_proxy` / `https_proxy` / `ALL_PROXY` / `all_proxy`，并重建全局 `urllib` opener。同一 3ds Max 进程里的原版 Bridge、其它插件、其它 Python 脚本都会读到这些值。
- `NO_PROXY` / `no_proxy` **合并**用户原有白名单再追加 `127.0.0.1,localhost,::1`，不会覆盖掉企业内网或本地服务的免代理条目；卸载时逐字还原全部 8 个变量。
- Studio 的独立 Edge / CDP 连接使用显式 `ProxyHandler({})` 直连回环，不受注入影响；`NO_PROXY` 中的回环地址也是这层保护。
- 内核只绑定 `127.0.0.1`、`allow-lan: false`，带随机入站鉴权，不开控制面；含凭据的 `config.yaml` 在内核读完后立即删除，凭据只留内存。
- 订阅自带 `rules` / `dns` / `proxy-groups` 全部丢弃，规则收敛为一行 `MATCH,Tripo-Route`，健康探测指向 `https://www.tripo3d.ai/`（每 60 秒一次，启用后才产生）。原先的 `cdn.tripo3d.ai` 在多个出口节点上 TLS 握手中断，会让 fallback 组把所有节点误判为失败，详见 [国际版 Studio 接入](STUDIO-INTL.md)。

因此：如果 Max 里同时装有依赖直连或专用代理的其它插件，配置订阅前请先在测试场景验证；有问题用 `TRIPOMAXAI_PROXY_OFF=1` 立即回退。没有 Qt 事件循环的环境（例如命令行导入 bootstrap）会跳过注入，按直连运行并打印提示。

## 验收边界

0.6.2 只做了源码与离线层面的修复与自检：

- 未启动 3ds Max，未验证 QTimer 在真实 Qt 事件循环中的调度；
- 已在本机用官方内核、真实订阅与真实出口节点做过只读连通性测试，但没有在 3ds Max 进程内验证；
- 未验证代理对真实 Tripo 请求、Bridge 或宿主其它插件的实际影响。

需要手动验收时，先在测试场景只验证「插件能加载、面板出现、直连请求正常」，再单独验证配置订阅后的连通性。相关约定见 [开发版运行说明](../RUNNING.md) 与 [原生 Studio 资产页](STUDIO-NATIVE-ASSETS.md)。

## 分发包（可选的本机构建）

`scripts/build_proxy_bundle.py` 加 `scripts/build_bundle.py` 可以生成本地分发版安装包：

- 订阅地址写成 `src/tripo_max_ai/assets/ui-theme.dat`，内容是 XOR + base64 的轻量混淆，
  文件名混在 UI 资源里。**这只是防随手翻看，不是加密保护**，懂行的使用者仍能还原，请勿按保密方案使用。
- 生成脚本从本机 `proxy.json`、环境变量或命令行参数读取地址，**脚本与源码都不含明文订阅链接**；
  `ui-theme.dat` 与 `bin/mihomo.exe` 由 `.gitignore` 排除，不 commit、不 push。
  带凭证的 zip 放在 `releases/`，同样不入库，**不要上传到公开仓库或 GitHub Release**。
- 读取优先级：环境变量 `TRIPOMAXAI_SUBSCRIPTION_URL` > 本机明文 `proxy.json` > 包内伪装数据；
  用户自行配置时始终覆盖分发默认值。`TRIPOMAXAI_PROXY_OFF=1` 仍可一键关闭。
- 官方 mihomo 内核随包放在 `src/tripo_max_ai/bin/mihomo.exe`，`install.py` 整体拷贝目录，
  最终用户无需另外安装内核。

