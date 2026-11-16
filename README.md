# TripoMaxAI

最新版本：**0.6.2 开发版**，把 Studio 资产页的「下载模型 / 发送到 Max」接到真实导出链路（显式确认 → 导出 → 轮询 → 下载 → Bridge 队列），见 [原生 Studio 资产页](docs/STUDIO-NATIVE-ASSETS.md)。此前 0.6.1 修复超时端口导致 Edge 不启动的错误并新增 [连接诊断](docs/STUDIO-CONNECTION-FIX.md)；0.6.0 新增原生文生模型表单、任务记录、进度查询与显式 FBX 导出，见 [操作与验收](docs/STUDIO-TEXT-WORKFLOW.md)。0.6.2 还接入了 [国际版 Studio 只读会话](docs/STUDIO-INTL.md)：本机实测直连国际站全部超时，启用插件内置代理后可访问。代码已接入，真实云端与 Max 运行尚未验证；其它 Studio 原生生成功能仍待实现。

3ds Max 内的 AI 专项插件。顶部提供 **Studio / API 模式**：原生 Studio 资产页与现有 API 工作区切换，详见 [模式说明](docs/STUDIO-API-MODES.md)。当前源码 **0.6.2 开发版**：包含 AI 创建、Smart UV、材质生成、绑骨检查、自动绑骨和动作生成的界面、任务链与应用代码；Bridge 已合并为插件内置导入服务（单一插件，独占 60630）。**新增流程尚未在 Max 和真实云端验证**，不能将源码完成当作运行验收通过。

工作区采用截图所示的左侧功能导航，包含图片、模型、部件拆分 / 补全、重拓扑、展UV、贴图、局部重绘、纹理放大、PBR、绑定和动画。原生 API 与 Studio 专属路径详见 [工作区说明](docs/STUDIO-WORKSPACE.md)。顶部统一账号设置，支持国内/国际，Key 使用 Windows 加密保存，四个入口共用，历史任务保留原区域。Max 承担常规建模、UV、绘画、动画、渲染和文件输出；本项目处理 AI 请求、候选及其与当前 Max 对象的交接。

加载方式见 [开发版运行说明](RUNNING.md)，本轮三项功能和验证边界见 [UV、贴图、动画](docs/PROCESSING-WORKFLOWS.md)。

## 设计入口

| 文档 | 内容 |
|---|---|
| [产品与四项工作流](docs/01-product-workflows.md) | 范围、具体输入输出、独立使用和组合使用 |
| [交互与信息架构](docs/02-interaction.md) | 四个主入口、共用任务区、候选与应用、异常交互 |
| [模块与宿主接入](docs/03-architecture.md) | Max 主线程、Bridge 适配、服务与文件层、安装隔离 |
| [数据与应用契约](docs/04-data-and-application.md) | 目标、输入版本、状态、四种结果、应用和回退 |
| [实施与验收](docs/05-delivery.md) | 技术验证、制作批次、验收门槛和当前完成范围 |
| [设计决策](docs/DECISIONS.md) | 用户裁定及本轮技术取舍 |
| [可读功能契约](contracts/features.json) | 四项功能和允许的应用语义 |
| [可选本地代理运行时](docs/PROXY-RUNTIME.md) | 订阅配置、主线程注入边界、进程级副作用与验收范围 |
| [国际版 Studio 只读会话](docs/STUDIO-INTL.md) | 直连 / 代理可达性实测、接口面静态证据与接入边界 |
| [导出模型到 Max 工程](docs/STUDIO-EXPORT-TO-MAX.md) | 官网 Bridge 分块传输协议与插件本地导入链路的对照 |
| [单一插件融合与旧插件卸载](docs/BRIDGE-MERGE.md) | 60630 归属、安装接管、一键卸载与验收边界 |
| [来源记录](references/README.md) | 原项目参考、Bridge 快照和哈希 |
| [UI 分支路线与探针计划](docs/BRANCH-ROUTES.md) | 自建 UI 的候选容器（R1–R3）与数据层（R4/R5）、探针与决策闸口 |
| [官方 API v3 功能面对照表](docs/API-V3-COVERAGE.md) | R4 数据层调研：v3 端点清单与项目功能覆盖缺口 |
| [三层集成设计](docs/UI-INTEGRATION.md) | 自建前端 / auroraview 容器 / Studio 数据层的目录、握手协议、命令契约、端口与分期 |
| [R1 工作台四模式分析](docs/R1-MODES.md) | 国内/国外 × Studio/API 四模式（顶栏直显当前模式）：能否共用一种 UI、旧插件 API 模式对照、需重设计的部件、增/减清单与接线边界 |
| [R1 工作台复刻设计](docs/R1-UI-REPLICA.md) | 官网布局证据 → 四区实现（无 3D 视口 / 无最近任务 / 资产库 124px 窄侧栏可关闭 / 顶栏同宽收窄 / 7 项筛选收成一行下拉 / 区域零黑缝）、视觉令牌、6 域 10 项功能面板、action 接线与验收清单 |

## 本地目录

```text
TripoMaxAI/
  docs/                   设计与验收计划
  contracts/              功能、结果与应用语义
  src/                    独立插件实现
  scripts/                独立校验工具
  references/             来源记录和未改动的 Bridge 本地快照
  verification/           静态校验与隔离记录
  PROJECT.json            本地项目边界及状态
```

项目独立放置在 `E:/AIPJ/TripoMaxAI`，不是原移动端项目的子目录。参考源为 `E:/AIPJ/3DModeling` 和桌面 Bridge；本项目不将它们作为可写目录，不启动旧 Unity 工程。安装 TripoMaxAI 时会自动停用旧的独立 Tripo Bridge（先备份再停用），可用 `uninstall_legacy_bridge.ms` 一次性卸载其残留。

`references/upstream/Tripo3d_3dsMax_Bridge` 是只读分析快照，不是可安装成品；`src/tripo_max_ai/upstream_bridge` 才是合并后的内置导入服务。唯一安装入口是项目根目录 `install.ms`（配 `install.py`）；清理旧插件用 `uninstall_legacy_bridge.ms`（配 `uninstall_legacy_bridge.py`）。

## 本轮校验

运行 `python scripts/verify_project.py`，检查文档内部链接、功能契约和 Bridge 快照完整性；再运行 `python scripts/verify_bridge_merge.py` 校验单一插件融合。结果见 [verification/latest.json](verification/latest.json)。该校验不证明 Max、云服务或四项功能已运行通过。

后续从 [P0 验证](docs/05-delivery.md) 开始；展UV回写、贴图材质适配和动画骨架/动作往返均须取得真实 Max 证据。
