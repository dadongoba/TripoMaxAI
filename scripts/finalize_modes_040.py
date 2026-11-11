from pathlib import Path
import ast,json,hashlib,zipfile
root=Path(r'E:\AIPJ\TripoMaxAI');src=root/'src/tripo_max_ai'
p=src/'ui/studio_web.py';text=p.read_text(encoding='utf-8')
old='''            profile = profile_type("TripoMaxAI-Studio-"+region,self)
            profile.setPersistentStoragePath(str(storage/"storage"))
            profile.setCachePath(str(storage/"cache"))
            profile.setPersistentCookiesPolicy(profile_type.ForcePersistentCookies)
            profile.downloadRequested.connect(self.download_requested)
            self._profiles[region] = profile'''
new='''            profile = self._profiles.get(region)
            if profile is None:
                profile = profile_type("TripoMaxAI-Studio-"+region,self)
                profile.setPersistentStoragePath(str(storage/"storage"))
                profile.setCachePath(str(storage/"cache"))
                profile.setPersistentCookiesPolicy(profile_type.ForcePersistentCookies)
                profile.downloadRequested.connect(self.download_requested)
                self._profiles[region] = profile'''
if old not in text:raise RuntimeError('Missing profile marker')
p.write_text(text.replace(old,new),encoding='utf-8')
p=src/'ui/panel.py';text=p.read_text(encoding='utf-8').replace('"""Four AI workflows in the visual language of the original Tripo Bridge."""','"""Studio / API workspaces sharing the original Tripo Bridge and Max host."""');p.write_text(text,encoding='utf-8')
for rel in ['src/tripo_max_ai/__init__.py','install.py','scripts/build_bundle.py','README.md','RUNNING.md']:
    p=root/rel;p.write_text(p.read_text(encoding='utf-8').replace('0.3.2','0.4.0'),encoding='utf-8')
(root/'docs/STUDIO-API-MODES.md').write_text('''# Studio / API 模式 · 0.4.0

## 工作区

顶部固定“Studio 模式 / API 模式”。首次默认 API，之后记住上次模式。切换保留各自页面和 API 任务，不自动提交生成，也不取消已提交任务。

- Studio：Max 停靠窗口 → QWebEngineView 加载原版 Studio → 原 Tripo Bridge 本机 WebSocket → 原版下载 / 导入器 → Max 场景。
- API：保留当前创建、拆分、补全、重拓扑、UV、贴图、部件重绘、绑骨和动作工作流，仍使用全局区域 / API Key。
- API 页面中的 Studio 专属工具按钮改为切入内嵌模式，取消侧栏重复 Studio 导航。

## Studio 操作

1. 切换 Studio 模式；第一次进入才导入宿主匹配的 QtWebEngine 模块并加载网页。
2. 选择国内 / 国际 Studio，在网页内自行登录。登录弹窗使用同一站点 profile，在插件中显示。
3. 点击“放大”可将插件浮动为 1280×900 窗口；缩放、刷新、首页、前进与后退为原生浏览器操作。
4. 在 Studio 页面使用原有 DCC Bridge 连接和“发送到 3ds Max”操作，模型交接继续使用原版 Bridge。不会另启第二套服务或修改其 82 个源文件。
5. 网页文件上传使用浏览器原生文件选择；普通网页下载会询问保存位置，不自动执行导入。

国内入口：https://studio.tripo3d.com/zh/workspace/generate

国际入口：https://studio.tripo3d.ai/zh/workspace/generate

Studio 与 API 登录、额度分别管理。网页不接收 API Key，也不暴露 Python / Max WebChannel。网页会话及缓存分区存放于用户插件数据目录 studio_browser/cn 与 studio_browser/ov，不随源码和安装包分发。外部浏览器的登录状态不会自动同步到内嵌页面。

## 点击生成没有明显反馈

源码中发现：参数校验异常和请求状态只写到滚动页面底部，生成按钮固定后可能看不到这些信息。本版将状态与进度放到固定生成按钮旁，同时保留完整任务区域的状态；用户点击操作的异常弹窗提示。后台执行器无法启动时会恢复按钮，避免一直保持不可点击。

这只修复已确认的反馈路径，不能证明用户当次请求的实际失败原因已经确定。重新点击后如果缺 Key、参考图或参数冲突，会明确显示；网络 / 服务错误也会显示实际错误。没有自动重试 POST，提交结果未知仍需核对平台。

## 验证边界与手动检查

本轮只读取宿主安装文件、源码与官方文档，完成语法解析和静态引用检查。没有启动 / 操作 Max、创建 WebEngine 实例、执行功能测试、登录 Studio、读取用户 Key 或提交真实 API 任务。

手动检查顺序：

1. 运行根目录 install.ms，标题应为 TripoMaxAI · 0.4.0 开发版。
2. API 模式点击未满足输入的生成操作，确认固定状态与错误弹窗可见。
3. Studio 模式确认页面加载，使用放大按钮后检查三维预览、输入、登录和文件选择。
4. 通过网页 DCC Bridge 发送一个已有结果到 Max，确认原版接收和导入行为。
5. 切换回 API，确认之前的参数和任务仍在。

Max 自带 QtWebEngine 是否兼容当前 Studio 的脚本、WebGL、登录服务及本机 WebSocket，还没有运行证据。加载或初始化失败会在面板显示错误，API 模式保留；“在浏览器打开”为明确的用户选择，不会暗中替代内嵌显示。没有关闭证书检查、浏览器沙箱或修改系统安全设置。

## 官方组件资料

- https://doc.qt.io/archives/qt-5.15/qwebengineprofile.html
- https://doc.qt.io/archives/qt-5.15/qwebenginepage.html
- https://doc.qt.io/archives/qt-5.15/qtwebengine-features.html
''',encoding='utf-8')
p=root/'scripts/build_bundle.py';text=p.read_text(encoding='utf-8').replace('root / "docs" / "STUDIO-WORKSPACE.md"]','root / "docs" / "STUDIO-WORKSPACE.md", root / "docs" / "STUDIO-API-MODES.md"]').replace('"stage": "four_workflows_unverified"','"stage": "studio_api_modes_unverified"');p.write_text(text,encoding='utf-8')
p=root/'RUNNING.md';text=p.read_text(encoding='utf-8');text+='\n## Studio / API 模式\n\n顶部选择两种模式。Studio 在插件内加载官网并复用原 Bridge；API 保留原工作区与全局 Key。首次默认 API，之后记住选择。登录、额度与会话分别管理。创建按钮附近新增固定状态、进度与错误提示。详见 [模式说明与手动检查](docs/STUDIO-API-MODES.md)。\n';p.write_text(text,encoding='utf-8')
p=root/'README.md';text=p.read_text(encoding='utf-8');text=text.replace('3ds Max 内的 AI 专项插件。','3ds Max 内的 AI 专项插件。顶部提供 **Studio / API 模式**：官网内嵌与现有 API 工作区切换，详见 [模式说明](docs/STUDIO-API-MODES.md)。');p.write_text(text,encoding='utf-8')
for rel in ['PROJECT.json','contracts/features.json']:
    p=root/rel;data=json.loads(p.read_text(encoding='utf-8'));data['implementationVersion']='0.4.0'
    if rel=='PROJECT.json':
        data.update(sourceVersion='0.4.0',latestSourceLoadedInMax=False,runtimeValidated=False,sourceSyntaxChecked=False,implementationStage='studio_api_modes_unverified')
        data['workspaceModes']={'studio':'lazy_embedded_QWebEngine_original_Bridge','api':'existing_workflows_shared_regional_credentials','default':'api','persistentMode':True,'runtimeValidated':False}
        data['apiClickFeedback']={'pinnedStatus':True,'pinnedProgress':True,'errorDialog':True,'actualReportedFailureCauseConfirmed':False}
    else:data['workspaceModes']=['studio','api']
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
# Source inspection only. No Qt, Max, plugin, account or network module is imported.
parsed={}
for p in src.rglob('*.py'):
    if 'upstream_bridge' in p.parts:continue
    parsed[str(p.relative_to(src))]=ast.parse(p.read_text(encoding='utf-8-sig'),filename=str(p),feature_version=(3,10))
for rel in ['install.py','launch.py','scripts/build_bundle.py']:
    ast.parse((root/rel).read_text(encoding='utf-8-sig'),filename=rel,feature_version=(3,10))
help_tree=parsed[str(Path('ui')/'help.py')]
topics=set()
for node in help_tree.body:
    if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='TOPICS' for t in node.targets):topics=set(ast.literal_eval(node.value))
missing=[]
for rel,tree in parsed.items():
    for node in ast.walk(tree):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {'help_row','help_heading','HelpButton'}:
            index=0 if node.func.id=='HelpButton' else 1
            if len(node.args)>index and isinstance(node.args[index],ast.Constant) and isinstance(node.args[index].value,str) and node.args[index].value not in topics:missing.append((rel,node.lineno,node.args[index].value))
if missing:raise RuntimeError('Missing help topics '+str(missing))
upstream_count=0
with zipfile.ZipFile(root/'releases/TripoMaxAI-0.3.2-development.zip') as archive:
    prefix='TripoMaxAI/src/tripo_max_ai/upstream_bridge/'
    for item in archive.infolist():
        if item.filename.startswith(prefix) and not item.is_dir():
            p=src/'upstream_bridge'/item.filename[len(prefix):]
            if hashlib.sha256(p.read_bytes()).digest()!=hashlib.sha256(archive.read(item.filename)).digest():raise RuntimeError('Upstream changed '+str(p))
            upstream_count+=1
if not upstream_count:raise RuntimeError('No upstream files compared')
report={'version':'0.4.0','method':'Python 3.10 AST grammar / help references / upstream byte comparison only','pluginSourceFiles':len(parsed),'helpTopics':len(topics),'unchangedUpstreamFiles':upstream_count,'maxOperated':False,'functionalTestsRun':False,'webEngineInstantiated':False,'cloudTasksSubmitted':False,'runtimeValidated':False}
(root/'verification/studio-api-modes-0.4.0.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
p=root/'PROJECT.json';data=json.loads(p.read_text(encoding='utf-8'));data['sourceSyntaxChecked']=True;p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report))
