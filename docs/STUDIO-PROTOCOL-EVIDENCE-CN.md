# 国内 Studio：资产与 Bridge 首次协议记录

来源：用户在独立 Edge CDP 会话中手动操作。采集已停止，679 条结构事件；未由助手提交、重放或重复任何导出/生成操作。

## 观察到的服务

业务主机为 `api-cn.tripo3d.com`，使用 Studio 的 `/v2/studio/` 路径。这与本插件 OpenAPI v2/v3 服务是两套接入边界，不能根据版本数字混用。

| 操作 | 方法与路径 | 观察到的字段 |
|---|---|---|
| 资产列表候选 | GET `/v2/studio/assets/v2` | 查询 asset_type、offset、size、type；响应 data.projects、total、max_assets |
| 工作台列表候选 | POST `/v2/studio/gallery/list` | next_cursor、size；响应 data.items、next_cursor、use_cache |
| 创建导出操作 | POST `/v2/studio/operation/export` | project_id、format、fbx_preset、texture_size、pack_uv、texture_packaging、动画及轴心选项等；响应 operator_id、operation_id、cache_hit |
| 批量进度 | POST `/v2/studio/progress` | ids 数组；响应 operator_id、id、status、progress、left_time |
| 取得命名下载链接 | POST `/v2/studio/operation/download_with_name` | file_name、operator_id；响应 data.model_url |
| 导出额度 | GET `/v2/studio/marketing/export-limit` | 响应 export_limit.total_count、used_count、is_valid、expire_at |

每个候选接口均观察到 HTTP 200；由于只记录结构，未保存 code/status 的实际业务值，不能据此声称成功语义已经验证。

## 自定义壳的下载链路

选择 Studio 项目 → 配置导出格式 → 创建导出操作 → 进度轮询 → 获取授权下载地址 → 本地资产 / 原版 Bridge。

须单独保存操作返回的 operator_id 与 operation_id，不能先假定两者相同。签名链接仅用于当前下载，不进入日志；过期后重新取得链接。导出请求具有副作用，不因超时自动重试，也不能假定不消耗额度。

`assets/v2` 与 `gallery/list` 是两个实际观察到的列表接口，尚未确认哪个对应哪些“历史”筛选，不应把所有列表直接拼成生成历史。

## Bridge

观察到 5 次本机连接建立事件、握手响应结构、心跳，以及一次 file_transfer_ack 回执。另有包含 fileId/status/message 和 fileId/success/message 的回执结构。记录器未保存布尔值或消息内容，因此只证明传输消息出现，不能独立证明 Max 导入成功。仍以用户实际看到的模型为验收依据。

发送帧为二进制；本轮未解码文件分块，不会从网络记录重建模型。继续使用原版 Bridge 代码及其单客户端服务，不另开 60630 服务。

## 还没有得到的证据

- Studio 的认证注入与会话过期处理；没有提取或保存 Cookie/Token。
- 列表分页/筛选的具体取值、导出参数默认值及可选枚举。
- 导出 ID 与查询 ID 的对应关系、任务终态枚举。
- 图片、H/P 模型生成及 UV、贴图、动画等处理提交接口。

这些能力继续保持未接入，不能用本次资产导出链路代替生成功能。当前不改变已安装 0.4.2 的界面，不需要用户为本次分析重装插件。

机器可读证据：`verification/studio-cdp-20261021-211150/analysis.json`。
