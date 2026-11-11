from pathlib import Path
import ast,json,subprocess,zipfile,hashlib
root=Path(r'E:\AIPJ\TripoMaxAI');src=root/'src/tripo_max_ai'
p=src/'ui/studio_web.py';text=p.read_text(encoding='utf-8')
text=text.replace('        page.scripts().insert(script)','''        collection = page.scripts()
        previous = collection.findScript("TripoMaxAI.StudioFocusDisplay")
        if not previous.isNull():
            collection.remove(previous)
        collection.insert(script)''')
text=text.replace('        for region in self._views:\n            self._apply_focus(region)','        for region,view in self._views.items():\n            self._install_focus_script(view.page())\n            self._apply_focus(region)')
p.write_text(text,encoding='utf-8')
p=src/'ui/studio_focus.js';text=p.read_text(encoding='utf-8-sig');text=text.replace('height:calc(100dvh - 48px) !important;','height:calc(100vh - 48px) !important; height:calc(100dvh - 48px) !important;')
text=text.replace('  style.textContent = `','  style.textContent = `\nhtml[${FLAG}] [${ATTR}="main"] { height:100vh !important; height:100dvh !important; }\nhtml[${FLAG}] [${ATTR}="container"] { height:100% !important; }')
p.write_text(text,encoding='utf-8')
for rel in ['src/tripo_max_ai/__init__.py','install.py','scripts/build_bundle.py','README.md','RUNNING.md']:
    p=root/rel;p.write_text(p.read_text(encoding='utf-8').replace('0.4.0','0.4.1'),encoding='utf-8')
(root/'docs/STUDIO-FOCUS-DISPLAY.md').write_text('''# Studio 精简显示 · 0.4.1

按用户要求，Studio 模式默认启用“精简显示”。规则依据 2026-10-21 只读查看的官方国际站工作区 DOM；未执行浏览器裁剪测试或 Max 测试。

## 显示内容

- 保留左侧 3D 工作台功能导航和当前操作面板。
- 保留右侧生成历史所在的资产区及其原有操作。
- 保留登录 / 账号入口，以及模型直传所需的 DCC Bridge 控件。
- 隐藏中央三维画布容器、首页 / 资产 / 创作者中心 / 资源等全站导航、方案推广、无关页头图标和 App 入口。
- 宽窗口：工作台与历史并排。小于 600 CSS 像素：历史区置于工作台下方，避免保留画布宽度造成横向空白。

此处保留的是官网承载历史的资产面板，未重新实现历史记录，也未在未登录状态下验证历史数据。登录后仍由官网显示对应账号的记录。

## 恢复与边界

取消“精简显示”立即撤销显示规则，恢复完整网页，不需要刷新或重新登录。修改后的选择会用于下一次加载和重启。

只在 studio.tripo3d.ai / studio.tripo3d.com 的 workspace 路径、顶层页面和隔离的 JavaScript ApplicationWorld 中运行。以 CSS 隐藏而非删除画布，不读取 Cookie、表单输入、令牌或账号数据，不发送网络请求，不点击生成或其它页面操作，不改官网源码和模型。

登录弹窗和子框架不注入。Cookie 选择、通知、文件选择与必要弹窗保持原样。隐藏三维画布会使依赖三维点选 / 画笔的操作不可直接使用，需要时恢复完整显示；这不代表停止 WebGL 的后台运行。

当前依据的可识别结构：viewer-background 画布容器、带 workspace/generate 链接的工作台兄弟容器、带 tablist 的历史兄弟容器及 header/nav 页头。官网结构不能匹配时撤销规则、保留完整页面并提示，不把网页裁剪为空白。

## 交付

只进行 Python / JavaScript 语法解析、帮助引用和包文件检查。没有启动或操作 Max、没有在浏览器执行显示脚本、没有登录 Studio 或提交生成任务。请手动安装后确认登录前后、切换功能页和生成历史的实际显示。
''',encoding='utf-8')
p=root/'scripts/build_bundle.py';text=p.read_text(encoding='utf-8').replace('root / "docs" / "STUDIO-API-MODES.md"]','root / "docs" / "STUDIO-API-MODES.md", root / "docs" / "STUDIO-FOCUS-DISPLAY.md"]');p.write_text(text,encoding='utf-8')
p=root/'RUNNING.md';text=p.read_text(encoding='utf-8');text+='\n## Studio 精简显示\n\n0.4.1 默认隐藏画布与无关页头，保留 3D 工作台、历史资产区和登录 / 账号入口，以及必要 DCC Bridge。取消“精简显示”可恢复完整网页。细节见 [显示规则](docs/STUDIO-FOCUS-DISPLAY.md)。\n';p.write_text(text,encoding='utf-8')
for rel in ['PROJECT.json','contracts/features.json']:
    p=root/rel;data=json.loads(p.read_text(encoding='utf-8'));data['implementationVersion']='0.4.1'
    if rel=='PROJECT.json':data.update(sourceVersion='0.4.1',latestSourceLoadedInMax=False,runtimeValidated=False,sourceSyntaxChecked=False,studioFocusDisplay={'defaultEnabled':True,'canvas':'hidden_not_removed','keep':['workbench','history_assets_panel','login_account','dcc_bridge'],'reversible':True,'runtimeValidated':False})
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
parsed={}
for p in src.rglob('*.py'):
    if 'upstream_bridge' not in p.parts:parsed[str(p.relative_to(src))]=ast.parse(p.read_text(encoding='utf-8-sig'),filename=str(p),feature_version=(3,10))
for rel in ['install.py','scripts/build_bundle.py']:ast.parse((root/rel).read_text(encoding='utf-8-sig'),feature_version=(3,10))
subprocess.run([r'C:\Program Files\nodejs\node.exe','--check',str(src/'ui/studio_focus.js')],check=True,capture_output=True,text=True)
topics=set()
for node in parsed[str(Path('ui')/'help.py')].body:
    if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='TOPICS' for t in node.targets):topics=set(ast.literal_eval(node.value))
missing=[]
for rel,tree in parsed.items():
    for node in ast.walk(tree):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {'help_row','help_heading','HelpButton'}:
            index=0 if node.func.id=='HelpButton' else 1
            if len(node.args)>index and isinstance(node.args[index],ast.Constant) and isinstance(node.args[index].value,str) and node.args[index].value not in topics:missing.append((rel,node.lineno,node.args[index].value))
if missing:raise RuntimeError('Missing help '+str(missing))
upstream_count=0
with zipfile.ZipFile(root/'releases/TripoMaxAI-0.4.0-development.zip') as archive:
    prefix='TripoMaxAI/src/tripo_max_ai/upstream_bridge/'
    for item in archive.infolist():
        if item.filename.startswith(prefix) and not item.is_dir():
            p=src/'upstream_bridge'/item.filename[len(prefix):]
            if hashlib.sha256(p.read_bytes()).digest()!=hashlib.sha256(archive.read(item.filename)).digest():raise RuntimeError('Upstream changed')
            upstream_count+=1
if not upstream_count:raise RuntimeError('No upstream references')
report={'version':'0.4.1','method':'Python 3.10 AST / JavaScript syntax only / help references / upstream byte comparison','pluginSourceFiles':len(parsed),'javascriptSyntaxParsed':True,'unchangedUpstreamFiles':upstream_count,'maxOperated':False,'functionalTestsRun':False,'displayScriptExecutedInBrowser':False,'runtimeValidated':False}
(root/'verification/studio-focus-0.4.1.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
p=root/'PROJECT.json';data=json.loads(p.read_text(encoding='utf-8'));data['sourceSyntaxChecked']=True;p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report))
