# Tripo Studio 工作台 UI 结构笔记（真实浏览器实地考察）

> 考察时间：2026-11-14，站点 studio.tripo3d.com（已登录）。目的：为本插件（3ds Max 面板）的功能分组与交互设计提供参照。

## 一、整体布局（五区）

```
┌────────────────────────────────────────────────────────────┐
│ 顶栏: LOGO | 3D工作台▼ | 首页 资产 活动 | 右侧:「发送至 3D 软件」按钮 │
├──────┬──────────────┬──────────────────────────┬───────────┤
│ 图标栏 │  左任务面板      │  中央 3D 视口              │ 右侧抽屉面板 │
│(约64px)│ (约240px)     │  (空态引导语+视口gizmo)     │ (可开关)    │
└──────┴──────────────┴──────────────────────────┴───────────┘
```

- **图标栏（功能域切换）**：竖排图标 + 竖排文字，选中项黄色高亮；带子功能的项有 ▼ 箭头。
- **左任务面板**：随图标栏切换整体替换，是单一任务的操作面板（一次只做一件事）。
- **中央视口**：空态显示引导语（「准备好创造新的 3D 模型了吗？」）+ 顶部活动横幅（New、免费试用）。
- **右侧抽屉**：「发送至 3D 软件」插件管理（Blender/3ds Max v1.0.2/Unity/Unreal/Maya/Cocos/Godot/ZBrush/SketchUp，各带开关 + 安装按钮 + 版本号；顶部有连接状态「未连接」告警条）。

## 二、图标栏 IA（功能分组）

| 分组 | 子项 | 说明 |
|---|---|---|
| **模型**（生成） | 无子项，但内部双页签：高精度模型 / 智能网格 | 主入口，默认选中 |
| **智能拆分** ▼ | 智能拆分、部件补全 | |
| **重拓扑** | 无子项 | |
| **智能 UV** | 无子项（New 标） | |
| **贴图生成** ▼ | 贴图生成、编辑、贴图放大、PBR | |
| **动画** ▼ | 3D 绑定与动画（绑定 + 动作库） | |

规律：**6 个功能域按「生成 → 网格处理 → UV → 贴图 → 动画」的资产加工流水线排序**；有多个子功能的才展开 ▼。

## 三、「模型」生成面板结构（最核心）

1. **页签**：高精度模型（50 积分）/ 智能网格 P2.0（100 积分）——两种质量档，价格直接标在按钮上。
2. **输入方式**：4 图标横排（两组共用同一套）
   - 单图上传（JPG/PNG/WEBP ≤20MB）
   - 多视图：前/左/右/后 四格上传
   - 多图：最多 10 张
   - 文本：提示词 0/1000 字 + 「T-套资」（模板/套用资产）+ 提示词增强按钮
3. **通用设置**（折叠入口，点开是弹出面板，非内嵌展开）：
   - 「几何与贴图」弹出面板：超清几何精度 / AI补全&3D增强 / 贴图生成 / 贴图质量（2K/4K/8K）/ 去光处理 / PBR / 拓扑（四边面|三角面）/ 面数控制（滑条 500–200万 + 数字输入）
   - 面板标题下注明「我们会自动保存您的设置以便下次使用」
4. **订阅专享区**（锁形图标分组）：分部件生成 New / 8K贴图 New / 模型私密性（仅分享▼）
5. **AI 模型选择**：卡片式下拉（v3.1-最高质量，预计耗时更久）
6. **主按钮**：`生成模型 ⓪50`——**费用以金币徽章内联在主按钮里**，未就绪时置灰。

智能网格页签的差异：通用设置只有「拓扑」；订阅区变成 模型私密性 + 生成数量（1/2/4）。

## 四、其他面板要点

- **智能拆分**：说明语「将模型拆分为可编辑部件」+ 适用示例图 + 「不适用于：四边面模型、已绑定骨骼的模型」（提前声明约束）+ 主按钮 40 积分。
- **重拓扑**：拓扑（四边|三角）/ 智能网格 P1.0 开关 / 面数控制（500–50000，默认 1万）/ 主按钮 10 积分。
- **贴图生成**：上传区（3 输入图标：贴图 / 几何 / 笔刷）+ 自定义贴图风格（N/A 选择器）+ 去光处理 + 贴图分辨率（2K/4K/8K）/ 主按钮 30 积分。
- **动画**：AI 模型选择（v2.5 适合动物）+ 自动绑定（20 积分）+ **动作库**：搜索框 + 分类chips（全部/基础/互动/专业…）+ 动作卡片网格（缩略图+名称）。
- **资产页**（顶栏切换整页）：页签「我的资产 / 已收藏」+ 筛选chips（全部/智能网格/无贴图/存在贴图/已骨骼绑定）+ 卡片网格（左上角小徽章标类型）；点卡片 → 全屏 3D 预览 + 右侧信息栏（作者+时间、模型名称、活动徽章、**提示词（可复制）**、模型信息折叠区、底部「立即创建」按钮）。

## 五、值得借鉴的交互模式（→ 本插件面板设计）

1. **左图标栏 = 功能域，左面板 = 单任务**：一个域一个面板，绝不在一个面板里塞多任务；本插件「生成/资产/登录」页签化与此同构。
2. **费用前置**：所有付费操作的费用（金币+数字）直接画在主按钮上，且页签本身也标价（高精度 50 / 智能网格 100）。→ 我们的「生成」「导出」按钮也应内联积分/计费提示。
3. **设置用弹出面板 + 自动保存**：低频高级参数收进「通用设置 >」弹出层，声明自动记忆。→ 插件的版本/面数/贴图参数可收进折叠区并持久化上次选择。
4. **订阅/付费能力单独分组**（锁图标「订阅专享」）：免费能力与付费能力视觉隔离，New 徽章引导尝试。
5. **输入方式用图标横排切换**，同一套设置面板复用（换输入不改设置结构）。
6. **不适用约束提前声明**（智能拆分列出不适用的模型类型），失败前置到输入侧。
7. **失败/状态可接回**：资产卡片保留提示词与完整信息；「最近任务」可从失败处恢复——与我们 M3b 的 resumable 设计一致。
8. **筛选chips + 卡片网格**是资产列表的标准形态；每卡片带类型徽章（智能网格/无贴图/已绑定）。
9. **右抽屉「发送至 3D 软件」**：DCC 插件列表带版本号 + 连接状态告警条——对应我们 Max 端「连接状态」的展示方式。
10. **主流程按钮置灰策略**：输入未就绪时按钮置灰但保持可见（价格始终可读），而不是隐藏。

## 六、对功能排序的建议（本插件面板）

按流水线顺序重排面板页签/分组：**登录 → 生成（文本/图片）→ 资产（列表+筛选+详情）→ 导入 Max（=「发送至 3D 软件」的对偶）**；生成面板内部按 Tripo 的顺序：输入方式 → 通用设置（折叠）→ 付费选项（单独分组）→ 模型版本 → 主按钮（内联积分）。

## 七、前端代码考察（bundle 静态分析，2026-11-14）

> 不止看截图：直接下载了 Nuxt 3 的全部 JS chunk（`/_nuxt/*.js`，共 ~4MB）做正则提取。原始 bundle 留在 `.workbuddy/tmp/studio-bundle/`。

### 7.1 技术栈与路由

- **Nuxt 3 + Vue + Pinia（store id 如 "config-store"）+ UnoCSS 图标（`i-tripo:*`）+ Ory Kratos（登录/注册/恢复/验证全是 `/self-service/*` 流程）**。
- 路由表：`/workspace/{generate, segmentation, retopology, smart-uv, texture, rigging}`、`/assets`、`/event`、`/migrate`、`/referral`、`/help` 等。
- 视口空态文案在 `ViewerWorkspaceComponentEmpty` 组件里（LowPoly 页签与 HighDetail 文案不同）。

### 7.2 关键枚举（与我们的状态机对齐）

- **任务状态**：`banned / cancelled / expired / failed / prepare / queued / running / success / unknown`
  → 与我们 M3b 的 `GENERATED_STAGES/FAILED_STAGES` 基本一致；他们还有 `banned`（NSFW 封禁）与 `expired`，值得补进失败分类。
- **模型版本**：`v2.5-20250123`、`v3.0-20250812`、`v3.1-20260211`（高精度）；智能网格 P 系 = `Nexus-v1.0-20260214`（P1.0）/`Nexus-v2.0-20260801`（P2.0）。
- **geometry_quality**：`standard | detailed`；**texture_quality**：`standard | detailed | extreme(8K)`。
- **贴图分辨率**：512 / 1024 / 2048 / 4096 / 8192；**texture_packaging**：`embedded | zip`。
- **导出格式**：`3mf / fbx / gltf(glb) / obj / stl / usdz`；**fbx_preset**：`3dsmax | blender | mixamo` ← 官方就有 3ds Max 预设，导出参数应显式传 `fbx_preset:"3dsmax"`。
- **重拓扑面数**：500–50000（重拓扑）/ 500–2,000,000（生成 face_limit 默认 2e6）。

### 7.3 生成提交参数（前端默认值对象，可当 API 契约参考）

```js
// text/image_to_model 默认值
{ enable_image_autofix:false, face_limit:2000000, generate_parts:false,
  geometry_quality:"detailed", model_version:"v3.1-20260211", negative_prompt:"",
  pbr:true, quad:false, smart_poly:false, texture:true,
  texture_alignment:"Image", texture_quality:"detailed" }
// HighDetail 页签附加: model_version / generate_parts(+segmentation_granularity: Simple|Balanced|Detailed)
//   / smart_poly / texture → delight + pbr + texture_alignment + texture_quality
// LowPoly(智能网格) 页签: model_version=Nexus(P2.0), quad, visibility; 生成数量 uNe=[1,2,4]
// 敏感内容检测命中 → 强制 visibility 私有 并告警
```

### 7.4 导出与下载

- `POST /v2/studio/operation/export`（计费）、`/operation/export-lite`、`/operation/export-public-model`、`/operation/export-batch`。
- 导出请求字段：`animate_in_place, animations, bake_animation_frame, enable_bake_animation, export_orientation(3MF→"-y"), export_vertex_colors, fbx_preset, format, model_version, name, pack_uv, pivot_to_center_bottom, project_id, texture_packaging, texture_size, with_animation`。
- **下载**：`POST /v2/studio/operation/download_with_name {operator_id, file_name}`——按 operator_id 换文件名下载，不是直接拿 URL。
- **进度**：`POST /v2/studio/progress {ids:[...]}` 批量轮询（非 WebSocket）。
- **自己拥有的项目导出不扣分**（`credits: project.is_owner ? 0 : 5`）。

### 7.5 完整积分价格表（前端常量）

```
Completion:5  Export:5  FLUX_1_pro:10
GenerateBase:15  GenerateBaseNexus:35  GenerateBaseNexusV2:100   ← 生成基础价（P2.0=100）
GenerateGeometryQualityDetailed:15  GenerateQuad:5  GenerateSmartPoly:20
GenerateWithTexture:25  GenerateTextureQualityDetailed:10  GenerateTextureQualityExtreme:20
GenerateGenerateParts:30
HomeImageToModel:40  HomeTextToModel:40   ← 首页快捷入口加价
Retopology_Quad:10  Retopology_Triangle:5  Retopology_SmartPoly:30
Rigging:20  Segmentation:40
TextureGeneration:10  TextureQualityDetailed:10  TextureQualityExtreme:20  TextureStyle:5
PBR:5  MagicBrush:5  Upscaler:10  UpscalerExtreme:20
UvEditGenerate:20  UvEditRetry:10
```
→ 按钮上的「50」其实是 GenerateBase(15)+Detailed(15)+Quad(5)+SmartPoly+Texture… 组合出来的套餐价，**价格是前端算好后展示的**，后端最终计费为准。

### 7.6 资产列表 API

- `GET /v2/studio/assets/v2?asset_type=&type=&offset=&size=20`（每页 20）
  - `asset_type`: `all / pbr / rigged / segmented / smart_low_poly / smart_mesh`
  - `type`: `all / textured / untextured`
  - 归属：`mine / collected`（对应「我的资产 / 已收藏」页签）
- 项目对象里有 `retry_info: {can_retry, can_show_retry, max_retries, remaining_retries, used_retries}` —— **服务端有重试配额机制**，印证我们「失败可接回」的设计；我们的 resumable 可以加「剩余重试次数」展示。

### 7.7 对本插件的新增设计要点

1. 导出请求显式带 `fbx_preset:"3dsmax"`、`texture_packaging:"zip"`（Max 需要贴图旁车文件）、`pivot_to_center_bottom` 可作为导入选项。
2. 失败分类补 `banned`（敏感内容，私有+告警，**不可重试**）与 `expired`。
3. 任务状态轮询用「批量 ids 进度接口」思路：我们 oneshot worker 的轮询同样可一次带多个任务 id。
4. 价格展示参考前端常量表：生成前本地预估积分并在按钮上内联，标注「以官方计费为准」。
5. 「智能网格」= 独立模型线（Nexus），与 v3.x 参数体系不同——UI 上应做成独立页签而不是混在同一组参数里。
6. 资产筛选 chips 的枚举可直接映射我们资产页签的过滤器。
7. ⚠️ 以上端点来自前端 bundle 逆向，仅供功能设计参考；插件运行时仍走 CDP 驱动官方 UI 的既有路线，避免直接调私有 API 的合规风险。

## 八、叶子层考察（零消耗项全部到底，2026-11-14）

> 方法按用户规则执行：源码优先（bundle 正则），截图仅用于确认运行态视觉。有消耗按钮一律停在确认层。

### 8.1 左栏各面板（叶子状态）

- **智能拆分**：说明+前后示例图 +「不适用于」两张红叉示例卡（四边面模型 / 已绑定骨骼的模型）+ 主按钮「开始拆分 40」（空态置灰）。
- **部件补全**：「自动将已拆分的模型补全为干净、封闭的网格」+ 示例图；空态无主按钮（依赖已拆分模型）。
- **智能 UV**：约束声明「三角面 ≤ 80,000 / 四边面 ≤ 40,000」+ 黄色按钮「上传 3D 模型」（外部模型走 `import_user_model` 入口）。
- **贴图生成**：3 输入图标（图片/风格/笔刷）+ 上传 JPG·PNG·WEBP ≤20MB + 「自定义你的贴图风格」选择器（默认「无」）+ 去光处理开关（New）+ 分辨率 2K/4K/8K（8K 锁+金币=订阅）+「生成贴图 30」。
- **编辑（局部重绘 / magic brush）**：双模式 `magicBrushType: Image(生成模式) | Color(绘制模式)` + 提示词 0/1000 + 「创意强度」滑条（默认 0.6，字段 weight）+「生成贴图预览 5」。
- **贴图放大**：为已有贴图模型提升分辨率，空态示例图。
- **PBR 生成**：为已有贴图模型创建 PBR 材质，「生成PBR 5」。

### 8.2 动作库（完整数据结构）

- 每个动作 = `{cover(CDN avif), label, tag[], type:"preset:<骨架>:<动作名>"}`，前端按 tag 过滤。
- **6 种骨架**：biped(96) / quadruped / hexapod / octopod / serpentine / aquatic —— 动作按骨架类型组织，v2.5 适用动物对应非 biped 骨架。
- **tag 体系**：全部 / 基础(17) / 情感(23) / 互动(17) / 专业场景(43) / 特定场景 —— 对应 UI chips。
- AI 模型下拉仅两项：`v2.5-适用于动物` / `v1.0-适用于类人角色`。

### 8.3 DCC 桥接矩阵（右抽屉「发送至 3D 软件」完整配置）

| DCC | key | 端口 | 格式 | fbx_preset | 贴图打包 | 版本 |
|---|---|---|---|---|---|---|
| Blender | blender | 60600 | FBX | blender | embedded | v1.1.0 |
| **3ds Max** | **3ds_max** | **60630** | **FBX** | **3dsMax** | **embedded** | **v1.0.2** |
| Unity | unity | 60610 | FBX | blender | zip | v1.0.1 |
| Unreal | unreal | 60620 | FBX | blender | zip | v1.0.4 |
| Maya | maya | 60640 | FBX | 3dsMax | embedded | v1.0.2 |
| Cocos | cocos | 60660 | FBX | blender | zip | v1.0.0 |
| Godot | godot | 60650 | FBX | blender | zip | v1.0.0 |
| ZBrush | zbrush | 60670 | OBJ(+顶点色) | blender | — | mac/win 双包 |
| SketchUp | sketchup | 60700 | GLB | blender | embedded | v1.0.0 |

- 每个桥接插件 zip 直链形如 `.../plugins/<dcc>-bridge/Tripo3d_<DCC>_Bridge-latest.zip`（CDN 可直接下载，**原版插件研究材料可从这里拿**）。
- **桥接走本地 TCP 端口**（3ds Max = 60630）——官方插件的「发送至」是网页→本地端口推送，不是轮询。
- **SketchUp 面数闸门**：超过 50,000 面直接拒绝传输并提示「请先进行重拓扑」（`polygon_limit`），无法确认面数也会拦截。→ 我们 Max 侧可做同类「面数超限建议重拓扑」预检。

### 8.4 新挖出的端点与机制

- `POST /v2/studio/operation/free-retry/{operator_id}` —— **失败后免费重试**（服务端 retry_info 配额对应的具体端点）。
- `GET /v2/studio/task/prompt/crazy?prompt=...` —— 文本提示词增强（免费 GET，无计费）。
- `POST /v2/studio/operation/import_user_model` —— 外部 3D 模型上传入库（智能 UV/重拓扑的入口）。
- 资产详情「模型信息」实际字段：**拓扑 / 面数(faces) / 顶点数(vertices) / 创建时间 / 原始名**。
- 导出面板：FBX 时显示 preset 三选（Mixamo / 3dsmax / Blender）；有贴图时显示贴图分辨率选择。

### 8.5 对本插件的增量结论

1. 官方 3ds Max 桥接 = 本地 60630 端口收 FBX（3dsMax preset、贴图 embedded）——我们的「导入 Max」链路与官方桥接语义对齐，可用官方 zip（CDN 直链）作对照参考实现。
2. 插件可加「面数 >50K 建议先重拓扑」的导入预检提示（借鉴 SketchUp 闸门）。
3. 失败任务的恢复 UI 可标注「免费重试（剩余 N 次）」，对应 `free-retry` 端点语义。
4. 提示词增强在官方是免费 GET——插件里做「增强提示词」按钮零成本可行。

### 8.6 真机补测：`prompt/crazy` 当前不可用（2026-11-15）

免费 GET 端点确实存在，但在已登录会话里用 6 组参数（中/英文、长短、不同 query 字段名）调用，
一律返回 `HTTP 400 / code=2005「提示词生成失败」`。属于官方服务端能力当前不可用，不是参数、
凭据或区域问题。本插件因此把「增强」实现为**优雅降级**：按钮保留、失败时原文一字不改、成功时可
一键撤销；若官方恢复，无需改前端，transport 的响应归一化会自动接上。

## 九、考察结论 → 落地清单

| 考察发现（章节） | 落地位置 | 状态 |
|---|---|---|
| 费用画在主按钮上（§3/§5） | `Generate.vue` `生成模型 ≈N 积分`，价格表常量 + 确认弹窗「以官方计费为准」 | ✅ |
| 版本卡片化说明（§3） | `Generate.vue` 版本说明行（v3.1 最高质量 / P2.0 四边面可编辑…） | ✅ |
| 设置自动保存（§3） | `Generate.vue` localStorage（版本/面数/贴图/四边面/质量） | ✅ |
| `banned` / `expired` 状态（§7） | `model_gen.py` FAILED_STAGES + banned 专属解释 | ✅ |
| SketchUp 面数闸门（§8.3） | `Generate.vue` 面数 >5 万黄色提示（只提醒不拦截） | ✅ |
| `retry_info` 失败可接回（§7） | 最近任务 + `resumable` + 导出失败不自动重试 | ✅ |
| FBX `preset=3dsmax`、贴图 zip（§7） | `export_body()`，导出落 ASCII 暂存根并搬 `.fbm` | ✅ |
| 重复导出的浪费（真机 45s–146s 烘焙） | worker `_reusable_export`：同项目 24h 复用 `result.zip`，真机「非常快」 | ✅ |
| 等待过程不能是黑盒（§5） | 生成页任务卡阶段文案 + 秒表；资产页按钮带阶段与计时 | ✅ |
| 资产筛选 chips + 我的资产/已收藏（§4/§7） | `AssetList.vue` 5 个 chips（含 `untextured`）+ 归属页签接线 | ✅ |
| 提示词增强免费 GET（§8.4） | `prompt.enhance` 全链路 + 增强/撤销按钮；服务端 400/2005 → 原文不变 | ⚠️ 官方侧不可用 |
| oneshot → 常驻管道 | 未做：进程生命周期风险压在已验收的付费链路上，收益只剩「列表/轮询更跟手」 | ⏸ 暂缓 |
| DCC 桥接本地 60630 端口（§8.3） | 未采用：插件走 CDP 驱动官方 UI，不碰私有 API / 本地端口 | ❌ 设计上排除 |
| 动作库 101 动作 / 智能 UV 约束 / PBR 等（§8） | 本轮范围外；后续 M4 候选 | 📋 待排期 |

> 结论：**§7/§8 的契约信息全部用于「避免踩坑」和「对齐官方语义」，不是用来直接调用私有 API。**
> 插件运行时的数据来源始终是官方页面自身的 `$request` 会话。
