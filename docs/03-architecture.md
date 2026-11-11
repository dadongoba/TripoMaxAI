# 模块与宿主接入

## 1. 总体结构

```text
Max 停靠窗口：AI 创建 / 展UV / 贴图 / 动画
               ↓
四项工作流协调器 + 共用任务/候选服务
      ↙                ↓                  ↘
MaxHostAdapter    ProviderAdapter       ArtifactStore
主线程、快照       Studio / Tripo API    文件、纹理、哈希
目标/应用         能力、请求、恢复        清单与引用保留
      ↑
BridgeAdapter：接收来件、导入结果、协议兼容
```

四项协调器分别实现业务，不在一个大控制器内用索引切换几十种参数。共用服务只负责目标、快照、任务、候选和应用生命周期，不复制几何编辑或渲染内核。

## 2. 计划目录

```text
src/tripo_max_ai/
  bootstrap/          注册、停靠面板与生命周期
  host/               Max 环境探测、主线程调度、目标与快照
  bridge/             Studio 来件与现有 Bridge 兼容接点
  providers/          云服务能力、请求、查询、上传与下载
  workflows/          create、uv、texture、motion
  candidates/         结果验证、预览、分支与提交
  artifacts/          持久文件、清单、引用、回收
  jobs/               任务库、attempt、恢复与对账
  ui/                 四项工具、任务、历史、设置
```

当前 `src` 已实现 0.1.0 工作流底座、Max 适配器与 Tripo 风格四入口面板。完整云链路与高级映射回写未开放，实施状态见 [实施记录](IMPLEMENTATION.md)。

## 3. 复用 Bridge 的边界

分析基线是 `references/upstream/Tripo3d_3dsMax_Bridge` 的原样副本，版本标记 1.0.2。它主要负责 Studio → Max 文件接收和导入，不提供当前 Max 对象上传、UV 回写、贴图或骨架动作映射。

保留现有 60630 Studio 文件通道；API 产物经内部导入服务，不创建第二个 WebSocket 客户端抢占 Studio 的单连接。不得将文件接收协议扩成任意脚本执行接口。

先验证三个接点：`ArtifactReady`、结构化 `ImportResult`、真实完成后的 `import_complete`。官方包没有稳定事件接口时，在本项目可部署副本中做最小且可追踪的适配补丁；不直接修改桌面原件，不使用难以审计的全局 monkey patch。

展UV、贴图和动画是新增双向交接流程，不能只靠已有导入按钮来实现。各流程需要独立的导出快照、结果验证和应用策略。

## 4. 主线程与后台

主线程处理 pymxs、Qt、对象枚举、几何/UV/材质/骨架快照、场景应用、原生导出/导入及 Undo。后台处理网络、文件、哈希、解包和任务库；后台不持有或访问 Max node 包装对象。

主线程将数据复制成纯数据后，后台才能做比较。一次仅执行一个场景写事务；大型原生操作是否可中断由真实宿主能力决定。任务工作期间允许继续用 Max 编辑，但输入变化会使候选进入待验证状态。

启动时预取 Max/Python/Qt、系统单位和导入导出器能力。源码显示较旧 Max 环境存在依赖障碍，因此以 2024 为最低候选、2025/2026 为优先验证环境；不依据安装器的版本声明直接判为通过。

## 5. 宿主接口边界

| 接口 | 作用 |
|---|---|
| capture_target | 固定场景会话、目标 GUID 集合、宿主版本和范围 |
| export_snapshot | 按功能导出当前所需输入，记录几何/UV/外观/骨架哈希 |
| validate_result | 生成兼容报告，不修改原场景 |
| begin_preview / end_preview | 创建并回收本次预览，不覆盖已应用状态 |
| apply_candidate | 根据功能和验证结果原子提交可回退的修改 |
| reconcile_import | 根据导入账本和场景标记处理崩溃后的未知状态 |

不存在通用“执行 AI 生成的 Python/MAXScript”接口。四项功能调用受控适配器；目标、结果类型和应用权限在进入主线程前校验。

## 6. 文件与格式

文件库使用稳定 ASCII 资产 ID 路径，中文作为显示名。模型、贴图、`.fbm`、原始动作和清单持久保存，不以签名下载 URL 充当长期资产。

```text
<data-root>/
  workflow.sqlite
  incoming/<transfer-id>/
  operations/<operation-id>/input/
  operations/<operation-id>/candidates/<candidate-id>/
  transactions/<transaction-id>/
```

创建的 Max 入场首选已验证的 FBX。云服务输入可能采用其它格式，须由各流程适配器负责，不要求四项用同一个格式。FBX 转换不构成 UV 对应或骨架兼容证明。

导入器的贴图错配、路径和 importer 参数恢复属于集成正确性；不得借此顺便改造用户全场景材质。已导入并可能被保存场景引用的产物，首期不自动回收。

## 7. 隔离与部署

TripoMaxAI 使用独立包名、面板 objectName、配置与数据目录。调试安装先验证与现有 Bridge 的共存；当前本地项目目录不是 Max userScripts，也不会因文件存在就启动。

后续安装器必须区分本项目文件与上游文件，不删除用户现有包。相同 Bridge 端口或重复注册时，先报告并提供明确的兼容策略，不能强行结束另一实例。
