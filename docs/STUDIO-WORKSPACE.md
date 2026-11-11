# Studio 风格工作区 · 0.3.0

依据：用户提供的 12 张从图片生成至动画的界面截图，以及 https://studio.tripo3d.ai/zh/workspace/generate 的实际可见页面。采用左侧顺序导航、深色内容区、圆角参考图区、折叠几何与纹理设置、底部固定黄色主按钮；功能说明仍仅通过对齐问号点击弹出。

## 导航与行为

| 入口 | 实现与交接 |
|---|---|
| 图片 | 文生图 / 单图编辑 / 四视图，独立图片模型、尺寸与可用比例 / 质量 / 背景；1–4 张以独立任务提交并分别计费；下载图片后可明确填入 H / P 的参考图 |
| 模型 | 先选高精度 H 或智能拓扑网格 P，再选图生 / 文生 / 多视图；下拉版本只显示所属系列，保持区域与 API 版本的历史绑定 |
| 部件拆分 | 当前 Max 对象导出 FBX → mesh/segment v1 或 v2 Beta → 查询 → 下载 → 显式转换 FBX → 导入结果分支 |
| 部件补全 | 选择成功的本地拆分任务 → AI 补全 / 快速封口 → 可选实际部件名 → 下载及导入新分支；不把任意模型文件冒充拆分任务 ID |
| 重拓扑 | 当前 Max 输入 → mesh/decimate v3.0 / v2.0 / v1.0，三角面 / 四边面、目标面数、烘焙；v3.0 可同步展开 UV |
| 展UV | 保留 Smart UV、展开预览及严格单网格 UV1 回写 |
| 贴图 | 保留文字 / 单参考图引导、纹理版本 / 质量 / PBR / 去光照，下载预览、分支导入及严格材质回写 |
| 局部重绘 | 原生路径：成功拆分任务 + 实际 part_names + 文字描述 → models/texture，仅按部件限定范围，导入检查；Studio 画笔重绘提供独立按钮 |
| 纹理放大 | Studio 专属入口：可导出当前 Max 模型并打开其文件位置，连接 Bridge 后打开 Studio，由用户上传、处理，再发送回 Max |
| PBR | Studio 独立 PBR 工具入口，另可跳到插件贴图页开启 PBR；该 API 路径会生成 / 重新生成材质，不声称保留外观不变 |
| 绑定 | 仅显示检查、骨架类型 / 规范及绑骨操作 |
| 动画 | 仅显示动作与原地选项，共用原有绑骨任务记录，生成并导入带几何 FBX |
| Studio | 集中管理 Bridge 连接、传输状态与原版面板 |

## 能力与限制

- 几何和材质结果先进入新分支；已有 Max 对象保留。新拆分 / 补全 / 重拓扑 / 部件重绘不提供未经验证的原地覆盖。
- 补全和部件重绘沿用拆分时的区域，要求原对象仍与提交快照一致。部件名称需使用实际返回名称，界面不会虚构部件列表。
- 公开文档没有列出与 Studio 三维画笔蒙版重绘、纯纹理放大、独立 PBR 转换完全对应的 API。没有构造猜测路径；对应工具明确标为 Studio 操作，文件上传由用户手动完成。
- 8K 重新生成贴图不等同于放大已有贴图；按部件生成不等同于像素蒙版绘画。两类操作在 UI 及帮助中分别说明。
- 图片数量按独立请求实现，不使用未公开的 n 参数。失败或提交结果未知会停止剩余提交，已取得的任务 ID 保留；查询和停止等待不会重新生成。
- 图片页当前为单参考图编辑；尚未提供 Studio 的多参考图融合、模板库。模型文件输入采用当前 Max 选择导出，已有文件可先导入 Max 再准备。
- 没有复制 Studio 的会员、试用、隐私、固定积分和账号状态等界面；本插件使用全局区域与 API Key，实际费用以平台为准。

## 官方 API 依据

- https://developers.tripo3d.ai/en/docs/generation-text-to-image
- https://developers.tripo3d.ai/en/docs/generation-image-to-image
- https://developers.tripo3d.ai/en/docs/generation-image-to-multiview
- https://developers.tripo3d.ai/en/docs/mesh-segment
- https://developers.tripo3d.ai/en/docs/mesh-complete
- https://developers.tripo3d.ai/en/docs/mesh-decimate
- https://developers.tripo3d.ai/en/docs/models-texture
- https://developers.tripo3d.com/zh/docs/animations-rig
- https://developers.tripo3d.com/zh/docs/animations-retarget

## 交付状态

只完成源码静态检查与打包，没有启动、加载、操作或测试 Max，也没有读取账号配置或提交真实云端任务。页面外观、安装加载和各工作流的真实返回均待用户手动验证。
