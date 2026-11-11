from pathlib import Path
import ast, json, hashlib, zipfile
root=Path(r'E:\AIPJ\TripoMaxAI'); src=root/'src/tripo_max_ai'
def edit(rel,old,new):
    p=src/rel;text=p.read_text(encoding='utf-8')
    if old not in text: raise RuntimeError('Missing '+rel+' '+old[:60])
    p.write_text(text.replace(old,new),encoding='utf-8')
edit('ui/panel.py','"TripoMaxAI · " + __version__','"TripoMaxAI · " + __version__ + " 开发版"')
edit('ui/panel.py','        self.footer_stack.setCurrentIndex(self.widget_indices[self.feature])','        self.footer_stack.setCurrentIndex(self.widget_indices[self.feature])\n        self.footer_stack.setFixedHeight(56 if hasattr(widget, "footer") else 0)')
edit('ui/processing.py','        layout.addWidget(help_heading(title, self.feature.value))','        self.title_label = QtWidgets.QLabel(title)\n        layout.addWidget(help_row(self.title_label, self.feature.value))')
edit('ui/processing.py','        rig = view == "rig"','        rig = view == "rig"\n        self.title_label.setText("绑定" if rig else "动画")')
edit('ui/creation.py','        form.addWidget(help_heading("AI 创建", "create"))','        self.creation_title = QtWidgets.QLabel("生成模型")\n        form.addWidget(help_row(self.creation_title, "generation_types"))')
edit('ui/creation.py','        is_image = self._active_category == "image"','        is_image = self._active_category == "image"\n        self.creation_title.setText("生成图片" if is_image else "生成模型")')
# Record exact implemented behavior and publicly undocumented Studio-only tools.
(root/'docs/STUDIO-WORKSPACE.md').write_text('''# Studio 风格工作区 · 0.3.0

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
''',encoding='utf-8')
p=root/'README.md';text=p.read_text(encoding='utf-8');text=text.replace('主入口为 **AI 创建、展UV、贴图、动画**。','工作区采用截图所示的左侧功能导航，包含图片、模型、部件拆分 / 补全、重拓扑、展UV、贴图、局部重绘、纹理放大、PBR、绑定和动画。原生 API 与 Studio 专属路径详见 [工作区说明](docs/STUDIO-WORKSPACE.md)。');p.write_text(text,encoding='utf-8')
p=root/'RUNNING.md';text=p.read_text(encoding='utf-8');a=text.index('## 页面组织');b=text.index('## AI 创建',a);text=text[:a]+'''## 页面组织

采用左侧导航与底部固定黄色主按钮。顺序为：图片、模型、部件拆分、部件补全、重拓扑、展UV、贴图、局部重绘、纹理放大、PBR、绑定、动画、Studio。模型先选 H / P 类型后再选版本；图片使用独立模型与请求。

部件拆分、补全、重拓扑和按部件局部重绘已接入公开 API。画笔蒙版重绘、纯纹理放大、独立 PBR 工具明确走 Studio；可准备当前 Max 文件后在 Studio 手动上传，通过 Bridge 发送回 Max。具体操作与限制见 [工作区说明](docs/STUDIO-WORKSPACE.md)。

'''+text[b:];p.write_text(text,encoding='utf-8')
p=root/'scripts/build_bundle.py';text=p.read_text(encoding='utf-8').replace('root / "docs" / "MODEL-CAPABILITIES.md"]','root / "docs" / "MODEL-CAPABILITIES.md", root / "docs" / "STUDIO-WORKSPACE.md"]');p.write_text(text,encoding='utf-8')
p=root/'PROJECT.json';data=json.loads(p.read_text(encoding='utf-8'));data.update(implementationVersion='0.3.0',sourceVersion='0.3.0',date='2026-10-21',implementationStage='expanded_workflows_unverified',runtimeValidated=False,latestSourceLoadedInMax=False,sourceSyntaxChecked=False)
data['primaryFeatures']=['create','parts','retopology','uv','texture','repaint','motion'];data['navigationPages']=['图片','模型','部件拆分','部件补全','重拓扑','展UV','贴图','局部重绘','纹理放大','PBR','绑定','动画','Studio'];data['studioOnlyTools']=['brush_repaint','texture_upscale','standalone_pbr'];data['workspaceDesign']='docs/STUDIO-WORKSPACE.md';data['generationTypes']={'H':'高精度模型','P':'智能拓扑网格','image':'生成图片'}
p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
p=root/'contracts/features.json';data=json.loads(p.read_text(encoding='utf-8'));data['implementationVersion']='0.3.0'
for feature,label,endpoint,action in [('parts','部件拆分 / 补全',['POST /v3/mesh/segment','POST /v3/mesh/complete'],'add_model_branch'),('retopology','重拓扑',['POST /v3/mesh/decimate'],'add_model_branch'),('repaint','按部件局部重绘',['POST /v3/models/texture'],'add_textured_branch')]:
    data['features'].append({'id':feature,'label':label,'targetType':'existing_asset','endpoints':endpoint,'applyActions':[action],'gates':['artifact_integrity','scene_epoch','source_version'],'runtimeValidated':False})
data['studioOnlyTools']=['brush_repaint','texture_upscale','standalone_pbr'];p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
# Static source analysis only; plugin and host modules are never imported.
parsed={}
for path in src.rglob('*.py'):
    if 'upstream_bridge' in path.parts: continue
    parsed[str(path.relative_to(src))]=ast.parse(path.read_text(encoding='utf-8-sig'),filename=str(path),feature_version=(3,10))
for rel in ['install.py','launch.py','scripts/build_bundle.py']:
    ast.parse((root/rel).read_text(encoding='utf-8-sig'),filename=rel,feature_version=(3,10))
help_tree=parsed['ui\\help.py']
topics=set()
for node in help_tree.body:
    if isinstance(node,ast.Assign) and any(isinstance(target,ast.Name) and target.id=='TOPICS' for target in node.targets):
        topics=set(ast.literal_eval(node.value))
missing=[]
for rel,tree in parsed.items():
    for node in ast.walk(tree):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {'help_row','help_heading','HelpButton'}:
            position=0 if node.func.id=='HelpButton' else 1
            if len(node.args)>position and isinstance(node.args[position],ast.Constant) and isinstance(node.args[position].value,str) and node.args[position].value not in topics:
                missing.append((rel,node.lineno,node.args[position].value))
if missing: raise RuntimeError('Missing help topics: '+str(missing))
# All bundled upstream source files must remain byte-identical to the already shipped 0.2.4 bundle.
upstream_count=0
with zipfile.ZipFile(root/'releases/TripoMaxAI-0.2.4-development.zip') as archive:
    for item in archive.infolist():
        prefix='TripoMaxAI/src/tripo_max_ai/upstream_bridge/'
        if item.filename.startswith(prefix) and not item.is_dir():
            local=src/'upstream_bridge'/item.filename[len(prefix):]
            if hashlib.sha256(local.read_bytes()).digest()!=hashlib.sha256(archive.read(item.filename)).digest():
                raise RuntimeError('Upstream changed: '+str(local))
            upstream_count+=1
if upstream_count==0: raise RuntimeError('No upstream reference files checked')
report={'version':'0.3.0','method':'Python 3.10 AST grammar parsing and source-data checks only','pluginSourceFiles':len(parsed),'helpTopics':len(topics),'missingLiteralHelpTopics':missing,'unchangedUpstreamFiles':upstream_count,'maxOperated':False,'functionalTestsRun':False,'cloudRequestsSent':False,'runtimeValidated':False}
(root/'verification/workspace-0.3.0.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
p=root/'PROJECT.json';data=json.loads(p.read_text(encoding='utf-8'));data['sourceSyntaxChecked']=True;p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report))
