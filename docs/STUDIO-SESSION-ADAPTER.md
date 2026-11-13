# Studio 自定义前端接入：只读会话层

2026-10-21。本轮没有启动或操作 Max，没有提交生成、处理、上传或导出任务。

## 已取得的结果

从用户已打开的国内 Studio 页面，通过 CDP 列出并取得 21 个官方公共脚本，总计 3,462,636 字节。下载未携带 Cookie 或登录 Header。源码及 SHA-256 记录在 `references/studio-public-code-20261021/manifest.json`，仅作分析参考，不应打入产品安装包或当成 SDK。

已整理 25 个静态请求封装，见 `contracts/studio-static-catalog-cn.json`。每项有来源文件、哈希、字符偏移及证据等级。请求字段是调用点观察结果，不是完整服务端 Schema；条件字段不能全部无差别发送，静态出现不代表当前账户有权限或已能运行。

## 认证与读取通路

官网请求层是 `window.useNuxtApp().$request`。其内部负责取得认证令牌、添加认证与设备 Header、处理返回数据，并禁用请求重试。插件适配器调用既有请求层，不读取 `$auth.token`、Cookie、localStorage 或令牌值。

实现：

- `src/tripo_max_ai/studio_browser_transport.py`：仅连接本机 CDP；明确限定国内域名、操作名称、路径与参数；不接受外部传入 URL、脚本、Header。
- `scripts/studio_session_worker.py`：在 Max 外部 Python 中运行，使用 JSON 行命令；依赖 websocket-client，不给 Max 安装或混用 Python 库。
- `create_readonly_studio_channel()`：统一层目前只启用已实际读取过的 assets.list；其余动作继续按证据状态关闭。

一次已有资产列表读取已成功返回 20 条资产。这里只验证读取通路，没有验证 Max 导入或生成功能。首次读取时 type 与 asset_type 的枚举归属理解反了，4 次请求返回 400；追踪官网调用点后已修正。实际字段为：

```json
{"type":"all","asset_type":"mine","offset":0,"size":20}
```

`type` 可见枚举为 all、rigged、smart_mesh、textured、untextured；`asset_type` 为 mine、collected。不能从字段名称自行猜测。

前端可发送：

```json
{"region":"cn","action":"assets.list","payload":{"type":"all","asset_type":"mine","offset":0,"size":20}}
```

会话进程仅返回前端所需的项目 ID、名称、操作 ID、状态及模型类型标志，不返回账号令牌或原始响应。日志和本次验收记录不包含实际项目 ID、名称、下载签名或图片内容。

## 静态分析带来的关键设计修正

1. 国内 Studio 的 P2 标签对应 Nexus-v2.0-20260801；P1 对应 Nexus-v1.0-20260214。OpenAPI 的 P2/P1 标识不能原样拿来调用 Studio。H3.1 的标识为 v3.1-20260211。
2. 图片请求与模型请求为不同管线；图片有单独 task_id/type 查询。当前发现的图片代码用于图片编辑与多视图，尚未确认与用户国际版截图中的独立图片页面完全一致。
3. 局部贴图重绘不是 operation/local_edit。后者属于网格局部修改。贴图流程是 retexture_generate → progress → get_retexture → 上传绘画结果 → apply_retexture，涉及相机矩阵、视口截图和部件对应关系。
4. 绑定是 pre_rig_check → rigging_model；动画使用 retarget_model。须根据检查结果保留 rig_type，不能都按人形发送。
5. 文件上传先申请 temporary_token，再走临时对象存储授权；不能将资源 URL 当作可直接提交的 image，通常需 bucket/key 和审核字段。
6. 当前国内导航与已加载代码中未定位到独立展 UV 提交接口。这只是本次范围内尚未找到，不代表 Tripo 全部区域或 API 没有该功能。原有 API 展 UV 不受影响，也不会冒充 Studio 功能。

## 对自定义界面的影响

自己的界面可以直接收取业务参数，通过本机会话进程发命令。官网页面仍须在现代浏览器中运行，以承载原站请求客户端和登录会话；前端不再需要把官网整张 UI 显示在 Max 中。

现有 0.4.2 插件 UI/安装包未修改。当前外部命令进程不是已经连接好的 Max 成品面板。后续应把外部进程接到独立 Studio 原生页，先展示资产列表与会话状态，再逐项开放有充分证据的提交动作。不能把静态路由表直接当作全部功能可用。

国际站只读会话已接入（见 [国际版 Studio 接入](STUDIO-INTL.md)），但登录过期、下一页、导出参数完整枚举以及生成功能仍未验证。需要实际任务才能确认的动作仍交由用户手动执行，不自动购买、生成或重复提交。

Bridge 连接窗口的打开方式与静态证据见 [连接 3ds Max Bridge 窗口](STUDIO-BRIDGE-CONNECT.md)。
