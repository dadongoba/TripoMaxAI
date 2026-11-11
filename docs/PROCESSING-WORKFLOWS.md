# UV、贴图、动画：0.2.0 实现与手动验收

## 本次完成的源码

| 入口 | 服务请求 | 输入和参数 | 返回 Max |
|---|---|---|---|
| 展UV | Smart UV `/v3/mesh/uv` | 当前对象 FBX、固定来源、是否烘焙贴图；提交前限制 8 万三角面 | 下载 UV 展开图、模型；FBX 转换与结果预览分支；严格单网格面角证明后的 UV1 粘贴修改器 |
| 贴图 | `/v3/models/texture` | 当前对象 FBX、文字或参考图、风格图、纹理版本、质量、PBR、去光照 | 下载并归档带材质模型；预览分支；证明几何、UV、材质槽一致后复制材质；明确选择时同时应用 UV1 |
| 动画 | `/v3/animations/rig-check` → `/rig` → `/retarget` | 同源输入检查、检查结果、骨架类型、Rig 版本、骨骼规范、受支持动作、原地选项 | 请求含几何体的 FBX，保留骨架和动作，导入独立角色，在 Max 时间轴预览和继续编辑 |

三项共用模型上传 `/v3/files`、任务查询 `/v3/tasks/{id}`、显式 `/v3/models/convert`，使用 `fbx_preset=3dsmax`，转换不重新拓扑、不打包 UV，并保留动画。原版 Bridge 副本本次没有改动。

## 使用方式

完整步骤见根目录 RUNNING.md。当前 Max 内仍是以前安装的 0.1.0，需要用户重新运行根目录 install.ms，看到 0.2.0 标题后手动操作。

- 展UV：准备当前选择 → 生成 UV → 下载展开图/模型 → 必要时转换 FBX → 导入检查分支 → 可选回写 UV1。
- 贴图：准备当前选择 → 文字或图片引导 → 生成材质 → 下载/转换 → 导入检查分支 → 可选复制材质到原对象。
- 动画：准备当前选择 → 检查 → 选择通过检查的任务并绑骨 → 选择成功绑定的任务和动作 → 生成 → 下载 → 导入动画角色。

任务下拉框区分检查、绑定、动作、转换任务。停止等待不会重新提交或取消已收费的云任务。异常提交保存独立状态，核对平台记录后可以填写已存在的任务 ID 接回查询。

## 回写保护和具体限制

UV 和材质回写通过本地候选与导入预览分支关联原输入。应用前重新检查场景、原对象几何/UV/外观指纹、资产文件哈希。只有单个原网格对应单个结果网格，且逐顶点位置和逐面角索引一致时允许继续。

UV 通过 Max ChannelInfo 的 UV1 粘贴修改器应用，检查应用后的几何、材质槽、对象变换没有变化，再核对 UV 面角。材质要求逐面材质 ID 及 UV 相符，或用户明确同意同时应用结果 UV1；以材质副本替换目标对象材质，不改其它对象共享的原材质。PhysicalMaterial、StandardMaterial、MultiMaterial 在本批适配范围；其它渲染器材质未适配。

云端或 FBX 可能重排顶点、拆分对象、更改单位或材质槽，这些结果会被严格回写检查拒绝，仍可用独立分支继续制作。此限制没有通过近似数量相等放行。UV 仅回写时不自动复制重烘焙材质，会改变原材质贴图定位；需同时接受重烘焙外观时使用结果分支。

动画不声称可将动作直接应用到任意已有 Max 骨架；本批完成独立带骨架与动作资产的往返代码。当前界面按 Rig v2.5/v3.0 的正式动作列表提供动作，不伪造鸟类或其它类型尚无文档预设的动作。

## 验证状态

本次仅做代码实现、源码语法解析、移植文件一致性核对和打包。没有运行单元测试、没有自动操作 Max、没有提交云任务。上述工作流和回写算法 **均待用户在 Max 中手动验证**，本文件不宣称宿主或云端运行通过。

手动验收至少覆盖：导出后原选择与 FBX 参数恢复；任务提交与查询；UV 图可显示；材质和贴图持久化；动画角色可播放；不匹配模型拒绝回写；匹配模型应用后的 Max 撤销；原 Tripo Bridge 继续工作。使用另存的测试场景验证即可，插件不会自动创建或重置场景。

## 接口与 Max 文档依据

- Smart UV：https://developers.tripo3d.ai/en/docs/mesh-uv
- 文件上传：https://developers.tripo3d.ai/en/docs/files
- 贴图：https://developers.tripo3d.ai/en/docs/models-texture
- 检查：https://developers.tripo3d.ai/en/docs/animations-rig-check
- 绑骨：https://developers.tripo3d.ai/en/docs/animations-rig
- 动作：https://developers.tripo3d.ai/en/docs/animations-retarget
- 格式转换：https://developers.tripo3d.ai/en/docs/models-convert
- 查询：https://developers.tripo3d.ai/en/docs/task-query
- Max ChannelInfo：https://help.autodesk.com/cloudhelp/2023/ENU/MAXScript-Help/files/3ds-Max-Objects-and-Interfaces/Interfaces/Core-Interfaces/Core-Interfaces-Documentation/C-D/GUID-6D5BC18A-98C1-40AA-9617-DC1F20B4AFB2.html
