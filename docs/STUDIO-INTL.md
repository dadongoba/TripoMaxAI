# 国际版 Studio 接入（0.6.2 · 只读会话）

本文记录 2026-11-13 的实测与接入范围。机器可读证据：[国际区只读记录](../verification/studio-intl-readonly-0.6.2.json)；国内协议基线：[国内 Studio 协议证据](STUDIO-PROTOCOL-EVIDENCE-CN.md)；代理说明：[可选本地代理运行时](PROXY-RUNTIME.md)。

## 一句话结论

**不通过插件，本机直连国际版 Tripo 全部超时；启用插件内置代理后，国际 Studio、官网与两个 API 主机都能访问。** 因此国际区以「只读会话」接入，付费动作仍不开放。

## 实测对比

| 目标 | 直连（不走插件） | 通过插件代理 |
|---|---|---|
| `studio.tripo3d.ai` | 超时 24.0s | 200，Nuxt 页面 |
| `studio.tripo3d.ai/zh/workspace/generate` | — | 200，Nuxt 页面 |
| `www.tripo3d.ai` | 超时 24.0s | 200 |
| `api.tripo3d.ai` | 超时 24.0s | 404（服务可达，根路径无内容） |
| `openapi.tripo3d.ai` | 超时 24.1s | 401（服务可达，需要凭据） |
| `cdn.tripo3d.ai` | 超时 24.1s | TLS 握手在多个出口节点上被中断 |
| `studio.tripo3d.com` | 200，215ms | 200 |

401 / 404 是正常业务响应，说明链路通、服务活着，不是失败。测试只发匿名 GET 到公开页面与公开静态 JS，没有登录、没有提交生成、没有创建导出、没有下载模型、没有消耗额度。

`cdn.tripo3d.ai` 原先被用作代理组的健康检查地址，但它在所有试过的出口节点上都 TLS 断连，会让 fallback 组把所有节点误判为失败。0.6.2 已把 `DEFAULT_HEALTH_URL` 改为实测稳定返回 200 的 `https://www.tripo3d.ai/`。

## 接口面证据

国际站首页引用的 **176 个公开 Nuxt chunk**（约 7.9 MB）中命中：

| 特征 | 次数 |
|---|---|
| `/v2/studio/` | 115 |
| `$request` | 34 |
| `useNuxtApp` | 2 |
| `/v2/studio/assets/v2` | 1 |
| `/v2/studio/progress` | 1 |
| `/v2/studio/operation/export` | 8 |
| `/v2/studio/operation/download_with_name` | 2 |
| `/v2/studio/marketing/export-limit` | 1 |

国内协议记录中的六个端点在国际站前端逐一出现，说明国际站复用同一套 `$request` + `/v2/studio/*` 客户端接口面。差别在业务主机：国内是 `api-cn.tripo3d.com`，国际是 `api.tripo3d.ai`；这个地址由官网页面自己的 `$request` 决定，插件不硬编码、不注入凭据。

**这是静态 bundle 证据，不是已采样的登录会话。** 它足以支持打开会话、导航工作台和发起只读列表请求，但不足以断言响应字段、分页语义或导出参数在国际站被接受。

## 怎么用

1. 确认分发包里带 `src/tripo_max_ai/bin/mihomo.exe`，且代理没有被 `TRIPOMAXAI_PROXY_OFF=1` 关掉。
2. 在 Studio 页顶部把区域切到 **「国际 Studio · 只读会话」**。
3. 点「登录 / 打开 Studio」，插件会在独立 Edge 中打开 `studio.tripo3d.ai`；登录由用户在浏览器里完成。
4. 点「连接 / 刷新」读取资产列表，或用工作台按钮进入对应页面。
5. 连不上时点「连接诊断」，它会显示 CDP 状态、当前区域的 Studio 页面数与 Python 环境。

## 落地路径：`/workspace/generate`（不带语言前缀）

「登录 / 打开 Studio」与「官网工具」入口都直接落在官网**工作台** SPA 页，而不是首页：工作台页才挂载 `useNuxtApp().$router`，插件用官网自己的 `$router.push()` 切换模块、再以 `Page.bringToFront` 置前；精简显示的 `allowedLocation()` 也只认 `/workspace` 路径。裸首页虽然同为 Nuxt 页，但不是工作台，路由切换与精简规则都会落空。

2026-11-13 逐个匿名 GET 实测（机器可读记录：[落地路径实测](../verification/studio-landing-paths-0.6.2.json)）：

| 路径 | 国内 `studio.tripo3d.com` | 国际 `studio.tripo3d.ai` |
|---|---|---|
| `/workspace/generate` | 200，工作台 | 200，工作台（需插件代理） |
| `/zh/workspace/generate` | **404，Nuxt 404 页** | 200，中文工作台（需插件代理） |
| `/en/workspace/generate` | **404** | **404** |
| `/`（首页） | 200，落地页 | 200，落地页（需插件代理） |

上一轮接入国际区时，把只在国际站测过 200 的 `/zh/workspace/generate` 误写成两站通用落地路径，导致默认国内区点「登录 / 打开 Studio」打开的是 404 页面。现已把 `STUDIO_LANDING` 与内嵌页 `STUDIO_URLS` 统一为 `/workspace/generate`；复用旧标签页时若 URL 仍以 `/zh/`、`/en/` 开头，会用官网路由推回工作台，不强制重载、不影响正常页面。

国际站直连全部超时，仍须通过插件代理访问（见上文实测对比）。国内站不受代理影响，直连即可。

## 接入范围

| 能力 | 国内 `cn` | 国际 `ov` |
|---|---|---|
| 打开 / 复用独立 Edge 会话 | ✅ | ✅ |
| 连接诊断 | ✅ | ✅ |
| 工作台导航与置前 | ✅ | ✅ |
| 资产列表（含筛选与翻页） | ✅ | ✅ 静态证据，未运行时验收 |
| 文生模型、任务查询、恢复 | ✅ 代码已接入 | ❌ 明确拒绝 |
| 导出、下载、发送到 Max | ✅ 代码已接入 | ❌ 明确拒绝 |

国际区的付费动作在 **UI 层和会话进程层各拦一次**，不是只把按钮置灰。理由：没有国际站的登录态与额度行为证据，误发一次导出可能产生真实费用。`create_readonly_studio_channel(..., region="ov")` 里 `assets.list` 能力也保持 `verified=False`，不会把它伪装成已验收能力。

## 仍未验收

- 真实 3ds Max 宿主与 Qt 事件循环；
- 国际站的登录态、会话过期、资产返回字段、分页与筛选取值；
- 国际站任何生成、导出、下载的参数接受情况；
- 订阅出口节点的稳定性（实测存在偶发 TLS 断连，重试可通）；
- 代理对同一个 Max 进程里其它插件的影响。

因此本文不宣称「国际版 Studio 已可用」，只宣称「只读会话已接通，且本机实测可通过插件访问国际版 Tripo」。相关操作见 [运行说明](../RUNNING.md) 与 [原生 Studio 资产页](STUDIO-NATIVE-ASSETS.md)。
