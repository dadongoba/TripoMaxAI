# TripoMaxAI

**3ds Max 内的 Tripo AI 工作台插件**：在 Max 停靠面板里完成 AI 生成、结果管理与资产交接；3D 预览、常规建模、UV、绘画、动画、渲染和文件输出仍由 3ds Max 承担，本项目负责 AI 请求、候选及其与当前 Max 对象的交接。

## 当前主线：R1 Web 工作台

`web/` 是基于 Vue 3 + Vite 的自建前端，按 Tripo Studio 官网工作台的**功能分组与 UI 布局**做 1:1 复刻，但只保留插件该有的部分：

| 分区 | 实现 |
|---|---|
| 顶栏（60px） | 与下方内容严格同宽（资产库展开 426px / 关闭 302px），直显当前模式、连接状态点、资产库开关、发送至 3D 软件 |
| 图标栏（54px） | 6 个功能域 / 10 项入口：模型、智能拆分、重拓扑、智能 UV、贴图生成、动画 |
| 任务面板（248px） | 生成参数与各功能域控件；「模型」域接 `model.*`，其余按官网控件复刻、主按钮禁用并明示未接线 |
| 资产库（124px） | 左任务面板一半宽的可关闭抽屉，7 项筛选收成一行下拉；生成结果以资产库为唯一入口 |

刻意不做的两件事：**没有中间 3D 视口**（预览交给 3ds Max 视口，右侧空间不塞内容）、**没有「最近任务」**（资产库已覆盖，非终态任务改为按需接回、只恢复跟踪而不重新下单）。区域之间零黑缝；视觉令牌（色板、圆角、字号、165 个官方 `i-tripo` 图标 mask）取自官网 SSR DOM 与三个 Nuxt 样式表，逐条证据见 [R1 工作台复刻设计](docs/R1-UI-REPLICA.md)。

顶栏下拉是 **区域 × 通道的四模式切换**：国内 Studio / 国外 Studio / 国内 API / 国外 API，按钮直接显示当前模式。四模式共用这一套四区外壳，差异只走能力矩阵与条件渲染；[四模式分析](docs/R1-MODES.md) 回答「能否共用一种 UI、哪些必须重做、增加还是减少」。**当前切换只是界面声明**：不新增 action、不产生云端请求、不提交付费任务。其中 API 模式的创建、后处理与任务状态机在旧插件 0.6.2 的 Qt 面板已跑通，R1 的 web 面板尚未接线。

## 已有基础：0.6.2 单一插件

`src/tripo_max_ai/` 是已落地的 Qt 面板与 Python 数据层：顶部 `QTabBar` 切换 **Studio / API 模式**（`QSettings` 记住模式，首次默认 api），12 个 API 功能页覆盖图片、模型、部件拆分 / 补全、重拓扑、展 UV、贴图、局部重绘、纹理放大、PBR、绑定、动画；Studio 资产页的「下载模型 / 发送到 Max」已接真实导出链路（显式确认 → 导出 → 轮询 → 下载 → Bridge 队列），见 [原生 Studio 资产页](docs/STUDIO-NATIVE-ASSETS.md)。统一账号设置支持国内 / 国际，Key 用 Windows DPAPI 加密保存、每区域独立，任务记录绑定原区域，提交结果未知不自动重发，见 [账号设置](docs/ACCOUNT-SETTINGS.md)。Bridge 已合并为插件内置导入服务（单一插件，独占 60630），见 [单一插件融合](docs/BRIDGE-MERGE.md)。国际版 Studio 只读会话见 [STUDIO-INTL.md](docs/STUDIO-INTL.md)。

## 验收边界

R1 Web 工作台目前只有**离线验证**：typecheck、`vite build`、静态预检 16/16、`pytest` 219 项、Playwright 在 1280 / 900 / 420px 及叶子面板、DCC 抽屉、属性页、关闭态等多状态截图复核。**Max 真机未验，未提交任何付费任务**。`PROJECT.json` 里多处 `runtimeValidated: false` 是当时的离线静态证据标记，不代表当前真机状态；源码完成不等于运行验收通过。

## 设计入口

| 文档 | 内容 |
|---|---|
| [R1 工作台复刻设计](docs/R1-UI-REPLICA.md) | 官网布局证据 → 四区实现（无 3D 视口 / 无最近任务 / 资产库 124px 可关闭 / 顶栏同宽 / 7 项筛选一行下拉 / 区域零黑缝）、视觉令牌、6 域 10 项面板、action 接线与验收清单 |
| [R1 工作台四模式分析](docs/R1-MODES.md) | 国内/国外 × Studio/API 四模式：能否共用一种 UI、旧插件 API 模式实现对照、需重设计的部件、增/减清单与真接线边界 |
| [三层集成设计](docs/UI-INTEGRATION.md) | 自建前端 / auroraview 容器 / Studio 数据层的目录、握手协议、命令契约、端口与分期 |
| [UI 分支路线与探针计划](docs/BRANCH-ROUTES.md) | 自建 UI 的候选容器（R1–R3）与数据层（R4/R5）、探针与决策闸口 |
| [官方 API v3 功能面对照表](docs/API-V3-COVERAGE.md) | R4 数据层调研：v3 端点清单与项目功能覆盖缺口 |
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
| [模式说明](docs/STUDIO-API-MODES.md) | 旧插件 Studio / API 双模式工作区 |
| [工作区说明](docs/STUDIO-WORKSPACE.md) | 原生 API 与 Studio 专属路径 |
| [UV、贴图、动画](docs/PROCESSING-WORKFLOWS.md) | 三项流程与验证边界 |

`references/` 是本地只读的来源记录与 Bridge 快照，**未随本仓库公开**（`.gitignore` 排除），因此仓库内没有 `references/README.md` 链接。

## 本地目录

```text
TripoMaxAI/
  web/                    R1 Web 工作台（Vue 3 + Vite 自建前端）
  src/tripo_max_ai/        Qt 面板、Python 数据层、内置 60630 导入服务
  docs/                   设计与验收计划
  contracts/              功能、结果与应用语义
  scripts/                校验与预检工具
  verification/           静态校验与隔离记录
  tools/                  真机验收辅助脚本
  PROJECT.json            本地项目边界及状态
  install.ms / install.py 唯一安装入口
  RUNNING.md              开发版运行说明
```

项目为独立目录，不作为其它工程的子目录；参考源仅作只读分析，安装时不作为可写目录，也不启动旧 Unity 工程。`src/tripo_max_ai/upstream_bridge` 是合并后的内置导入服务；安装 TripoMaxAI 时会自动停用旧的独立 Tripo Bridge（先备份再停用），可用 `uninstall_legacy_bridge.ms` 一次性卸载残留。加载方式见 [开发版运行说明](RUNNING.md)。

## 校验

Python 侧：`python scripts/verify_project.py` 检查文档内部链接、功能契约与快照完整性；`python scripts/verify_bridge_merge.py` 校验单一插件融合；`python -m pytest tests/ -q` 跑全量单测。

Web 侧：`npm --prefix web run typecheck`、`npm --prefix web run build`、`python scripts/preflight_web_m0.py` 做静态预检。结果见 [verification/latest.json](verification/latest.json)。**这些校验不证明 Max、云服务或付费功能已运行通过**；展 UV 回写、贴图材质适配、动画骨架 / 动作往返，以及 R1 Web 面板的宿主握手，均须取得真实 Max 证据。
