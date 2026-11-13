# 官方 API v3 功能面对照表（R4 数据层调研）

状态：**离线调研**，全部结论来自官方开发者文档（developers.tripo3d.com / platform.tripo3d.com，2026-11-14 抓取），未发起任何付费任务，未验证真实调用。配合 [UI 分支路线](BRANCH-ROUTES.md) 的 R4/R5 数据层决策（闸口 G3）。

## 1. 基本面

| 项 | 内容 |
|---|---|
| Base URL | `https://openapi.tripo3d.ai/v3`（国际）；国内站 developers.tripo3d.com，国内 base 需在控制台确认 |
| 鉴权 | `Authorization: Bearer {api_key}`，API Key 在 Tripo Console 创建管理 |
| 任务模式 | 异步：POST 建任务拿 task_id → GET /v3/tasks/{task_id} 轮询；生产可换 webhook 回调 |
| 计费 | 1 credit = ¥0.07；贴图 fast/standard 10 分、detailed 20 分、extreme(8K) 30 分；带贴图生成比仅几何多 10 分 |
| 模型家族 | H 系列（v3.1，最高 200 万面，H3.1 = `v3.1-20260211`）与 P 系列（P2.0 原生四边面，游戏拓扑）并行 |
| 已停止 | v2 API 2026-11-01 起停止接受请求（本项目 `generationApiVersions` 里的 "v2" 应视为死版本） |

## 2. v3 端点清单（官方文档口径）

| 分类 | 端点 | 说明 |
|---|---|---|
| 3D 生成 | `POST /v3/generation/text-to-model` | 文本生 3D（H/P 系列，`texture`/`pbr`/`texture_quality` 参数） |
| 3D 生成 | `POST /v3/generation/image-to-model` | 图片生 3D |
| 3D 生成 | `POST /v3/generation/multiview-to-model` | 多视图生 3D |
| 图像 | `POST /v3/generation/text-to-image` | 文本生图 |
| 图像 | `POST /v3/generation/image-to-image` | 图片风格化 |
| 图像 | `POST /v3/generation/image-to-multiview` | 图片生多视图 |
| 图像 | `POST /v3/generation/edit-multiview` | 编辑多视图 |
| 后处理 | `POST /v3/models/texture` | 贴图（贴图版本 v3.0/v3.5/v2.5，quality fast/standard/detailed/extreme，delight 去烘焙光照） |
| 后处理 | `POST /v3/models/convert` | 格式转换（GLB/FBX/OBJ/USDZ 等） |
| 后处理 | `POST /v3/mesh/segment` | 语义分割（部件拆分） |
| 后处理 | `POST /v3/mesh/complete` | 部件补全 |
| 后处理 | `POST /v3/mesh/decimate` | 重拓扑 |
| 动画 | `POST /v3/animations/rig-check` | 绑骨前检查 |
| 动画 | `POST /v3/animations/rig` | 自动绑骨 |
| 动画 | `POST /v3/animations/retarget` | 动画重定向 |
| 任务 | `GET /v3/tasks/{task_id}` / `POST /v3/tasks/list` | 查询 / 批量查询 |
| 文件 | `POST /v3/files` | 上传文件 |
| 账户 | `GET /v3/account/balance` | 查询余额 |

## 3. 对照：本项目功能 ↔ v3 端点

`primaryFeatures` 7 项 + `studioOnlyTools` 3 项（`PROJECT.json`）：

| 项目功能 | v3 等价物 | 结论 |
|---|---|---|
| create（AI 创建：文生/图生/多视图） | text-to-model / image-to-model / multiview-to-model | **覆盖**，含 PBR 与 quality 档 |
| 图片生成（候选/概念图） | text-to-image / image-to-image / image-to-multiview / edit-multiview | **覆盖** |
| parts 部件拆分 / 部件补全 | mesh/segment + mesh/complete | **覆盖** |
| retopology 重拓扑 | mesh/decimate；P 系列原生四边面（P2.0） | **覆盖** |
| texture 贴图（提示词/参考/PBR） | models/texture（texture_prompt、delight、8K） | **覆盖** |
| uv 展UV（Smart UV） | 无对应端点 | **缺口**：API 无显式 UV 展开能力 |
| motion（绑骨检查 / 自动绑骨 / 动作生成） | animations/rig-check + animations/rig + animations/retarget | **基本覆盖**；retarget 需动作源，动作生成上限待真测 |
| studioOnlyTools: brush_repaint 局部重绘 | 无对应端点 | **缺口**（texture_prompt 是贴图引导，不是笔刷局部重绘） |
| studioOnlyTools: texture_upscale 纹理放大 | 无独立端点；最接近的是 texture quality extreme(8K) | **部分缺口** |
| studioOnlyTools: standalone_pbr 独立 PBR | 无独立端点（PBR 只在生成/贴图参数里） | **缺口** |
| 导入 Max（下载模型） | models/convert 出 FBX/OBJ + 任务结果 URL | **覆盖**，且比网页 Bridge 更直接 |

## 4. G3 初步判定（待真测确认）

**2026-11-14 用户裁定：R4 整体不实施，避免浪费资源。** 本表降级为归档决策依据，不再投入实施与测试；R5（Studio 无头会话）为唯一数据层。将来若重启 R4，从 0 积分的余额只读探针起步。

- **核心工作流（创建 → 拆分/补全/重拓扑 → 贴图 → 绑骨动画 → 转 FBX 导入 Max）v3 全覆盖**，且登录从「无头 Edge + 验证码代填」退化成 API Key 输入框（DPAPI 存储，沿用现有账号设置层）。
- **四个缺口**全部集中在 Studio 专属精修工具：展UV、笔刷局部重绘、纹理放大、独立 PBR。若这四项对用户是刚需，R4 升主后仍需 R5（Studio 无头会话）兜底，或接受砍掉/后移。
- 计费体系独立于网页会员：网页送的 credit 不等于 API credit，切换前需在控制台确认余额（`GET /v3/account/balance` 探针即可）。
- 下一步（需真实 Key）：余额只读探针 → 一个 5 积分级最小生成任务 → convert FBX → 走现有 Bridge 导入，端到端验收后才可宣布 R4 可用。

## 5. 验收边界

本文为文档对照，**未发起任何 API 调用**，端点语义以官方文档为准且可能随版本变动；「覆盖」指官方文档列出了对应端点，不证明真实可用。付费任务边界与 [UI 分支路线](BRANCH-ROUTES.md) 一致。
