# 数据、结果与应用契约

## 1. 对象与记录

| 记录 | 必需内容 |
|---|---|
| TargetContext | 场景会话/持久场景标识、目标 GUID 集合、显示名、选择范围、宿主版本 |
| InputSnapshot | 快照 ID、实际导出文件及 SHA-256、几何/拓扑/面角 UV/外观/骨架摘要、单位与轴向 |
| Operation | operationId、功能、输入、provider/区域、参数摘要、父任务、阶段、attempt、提交结果 |
| Candidate | candidateId、来源任务/输入、产物清单与哈希、验证结果、预览状态 |
| Application | applicationId、candidateId、目标与执行时快照、应用类型、事务/Undo 关联、节点/资源清单和回退记录 |

名字不作为对象身份，当前选择不作为异步任务的动态目标。node handle 仅作当前会话定位辅助，不假定跨文件或重启保持不变。凭据不进入任务、manifest 或日志。

创建任务没有原对象时，目标类型为 `new_asset`，仍需绑定导入目标场景；其余三项必须明确 `existing_asset` 输入。

## 2. 共用任务状态

```text
draft → preparing → uploading → submitting → queued → processing
      → downloading → validating → candidate_ready
```

附加状态包括 `submission_unknown / failed / stopped_waiting / needs_target`。服务完成只产生候选，不自动应用。`preview_state` 和 `application_state` 是独立字段，不能塞在一个状态枚举里混淆保存与应用。

```text
预览：idle / active / stale / unavailable
应用：not_applied / applying / applied / failed / requires_branch
```

动作绑定检查具有同源依赖，不能把创建→展UV→贴图→动画当作固定任务状态。四项可独立创建任务或复用明确兼容的父结果。

## 3. 结果类型和应用门控

| 功能 | 结果类型 | 允许的应用 | 禁止的捷径 |
|---|---|---|---|
| create | model_asset | add_scene_objects | 默认替换用户已有模型 |
| uv | uv_candidate / model_asset | apply_verified_uv / add_model_branch | 只看顶点数就复制 UV；默默覆盖已有绘画 |
| texture | texture_set | apply_verified_material_channels | 把单组贴图套到全部子材质；重导模型覆盖编辑 |
| motion | rig_asset / animation_asset | import_rigged_branch / apply_verified_animation | 任意已有骨架直接套动作；把预览当已应用 |

细分门控：

- **UV：** 比较拓扑与面角映射、索引重排、允许的导出变换和目标 UV 通道；无法证明时采用模型分支。
- **贴图：** 验证几何/UV 同源、每个材质槽及通道绑定、数据贴图颜色空间和法线约定；共享材质影响超出目标时先分支。
- **动画：** 验证关节、层级、蒙皮、片段、时间、对象变换和资产来源。独立绑定角色导入与对已有角色应用是两种能力。
- **创建：** 产物完整、格式可导入、目标场景仍有效、纹理路径可持久引用；导入返回 false 或零新增对象不得报成功。

几何或 UV 哈希变化后，相关结果先进入 stale，不自动用近似匹配覆盖用户对象。仅放置变换变化是否仍可兼容，由具体应用策略判定，不能全局把 TRS 变化当作几何变化或完全忽略它。

## 4. 应用事务

1. 固定目标并重新采样必要状态，确认 scene epoch 和源版本。
2. 检查产物与兼容报告，准备原值、节点与资源清单。
3. 持久写入 `application_pending`，主线程执行一次有名称的应用事务。
4. 验证实际结果，更新场景标记和持久账本为 applied；失败恢复本次修改。
5. 如果 Max 或程序在两次写入之间崩溃，重启先对账，不盲目再次执行。

普通 Max 操作使用原生 Undo；文件下载和云任务不由 Undo 回滚。原生导入也不能假定一条 Undo 完整清理，因此本次新增节点与资源有独立补偿清单，不清理其它对象引用的共享资源。

“再次导入/应用”是明确用户动作；重复回调不新建第二份对象。幂等键包含功能、candidate、产物哈希、目标场景/对象和应用配置摘要，显式重复操作生成新 applicationId。

## 5. 失败与恢复

| 情况 | 规则 |
|---|---|
| 付费提交响应丢失，未拿到 taskId | 保留 submission_unknown，不自动重发提交 |
| 已知 taskId 查询中断 | 查询原任务，指数退避；配置沿用提交快照 |
| 转换或下载失败 | 恢复该步骤，不重建上游模型/贴图/动作 |
| 用户停止等待 | 终止本地等待，不声称服务取消或退款 |
| 换对象/工程、目标删除 | 原结果保留，应用禁用或等待定位原目标 |
| 导入或应用部分失败 | 补偿本次事务；保留原输入、候选和诊断 |
| 旧输入有可用结果 | 明示版本差异；允许看旧结果，不自动覆盖当前内容 |

## 6. 功能契约

[features.json](../contracts/features.json) 固定四项标识、标签、目标类型、输入摘要、允许应用动作与验证门控。它是设计契约，不是云端 API schema；实施时应与实际宿主和服务能力协商，不能把示例契约直接提交到 Tripo。
