from pathlib import Path
import shutil,ast,json,subprocess
root=Path(r'E:\AIPJ\TripoMaxAI');src=root/'src/tripo_max_ai';backup=root/'backups/0.4.1-before-layout-recovery';backup.mkdir(parents=True,exist_ok=True)
for name in ['studio_focus.js','studio_web.py']:
    shutil.copy2(src/'ui'/name,backup/name)
p=src/'ui/studio_focus.js';text=p.read_text(encoding='utf-8')
a=text.index('  style.textContent = `');b=text.index('\n  (document.head',a)
text=text[:a]+'''  // Never override site dimensions, flex/grid layout, backgrounds or image sizing.
  style.textContent = `
html[${FLAG}] [${ATTR}="canvas"],
html[${FLAG}] [${ATTR}="hide"] { display:none !important; }
`;
'''+text[b:]
a=text.index("    mark(main, 'main');");b=text.index("    var nav = header.querySelector('nav');",a)
text=text[:a]+'''    mark(viewer, 'canvas');
    // Keep the original DOM, sizing, viewport, header and asset panel unchanged.
    var panels = Array.from(workbench.children);
    if (panels.length === 2) {
      Array.from(panels[0].children).forEach(function (el) { if (text(el) === 'App') mark(el, 'hide'); });
    }
'''+text[b:]
text=text.replace("      mark(nav, 'nav');\n",'').replace("      mark(actions, 'header-actions');\n",'')
p.write_text(text,encoding='utf-8')
p=src/'ui/studio_web.py';text=p.read_text(encoding='utf-8')
text=text.replace('self.preferences.value("studioFocusMode",True,type=bool)','self.preferences.value("studioFocusDisplayV2",False,type=bool)')
text=text.replace('self.preferences.setValue("studioFocusMode",bool(checked))','self.preferences.setValue("studioFocusDisplayV2",bool(checked))')
text=text.replace('("首页",self.home)','("原网页",self.restore_original)')
text=text.replace('    def home(self):','''    def restore_original(self):
        self.focus_mode.setChecked(False)
        self.zoom.setCurrentIndex(self.zoom.findData(1.0))
        for region in self._views:
            self._apply_focus(region)
        self.status.setText("已恢复官网原始布局与 100% 缩放；可点击放大查看完整网页")

    def home(self):''')
text=text.replace('self.status.setText("精简视图已应用；模型直传使用 DCC Bridge")','self.status.setText("仅隐藏指定区域，保留官网原始布局；窄窗口可点击放大")')
p.write_text(text,encoding='utf-8')
p=src/'ui/help.py';text=p.read_text(encoding='utf-8');a=text.index('    "studio_focus":');b=text.index('\n',a)
text=text[:a]+'''    "studio_focus": ("Studio 显示恢复", "0.4.2 撤销上一版父容器尺寸、网格布局和页头高度的强制重排，首次默认显示官网原始布局。点击原网页可关闭精简并恢复 100% 缩放。\\n\\n精简目前仅隐藏画布和已识别的多余导航，不重新排列工作台或历史，也不修改背景和图片样式。窄窗口可能需要放大或横向滚动。\\n\\n登录、权限、生成与 Bridge 不变。若原网页仍缺图或错位，应排查内嵌浏览器的资源加载与内核兼容性；隐藏规则不能修复旧内核。"),'''+text[b:];p.write_text(text,encoding='utf-8')
for rel in ['src/tripo_max_ai/__init__.py','install.py','scripts/build_bundle.py','README.md','RUNNING.md']:
    p=root/rel;p.write_text(p.read_text(encoding='utf-8').replace('0.4.1','0.4.2'),encoding='utf-8')
(root/'docs/STUDIO-LAYOUT-RECOVERY.md').write_text('''# Studio 原始布局恢复 · 0.4.2

用户报告内嵌 Studio 背景图片丢失及网页 UI 混乱。已确认上一版样式脚本强制设置 html/body、父容器、header 和 workspace 的尺寸，并将原有 flex 工作区改为响应式 grid。这是明确的实现缺陷，已撤回。

本版首次默认原始网页（新的 studioFocusDisplayV2 偏好键，不沿用旧版自动精简开关）。新增原网页按钮，关闭精简并恢复 100% 缩放；不用重新登录。精简脚本只对识别区域应用 display:none，不再设置宽高、定位、flex/grid、背景、图片尺寸或自定义堆叠布局。历史区不再强制移到下方，窄窗口需放大或按官网布局滚动。

只读检查确认本机 Max 2024 的 PySide2 为 5.15.1，Qt5WebEngineCore.dll 为 5.15.1.29。Qt 官方版本表将 Qt WebEngine 5.15.0–5.15.1 对应到 Chromium 80.0.3987.136。该浏览器内核是否能完整处理当前 Studio 的样式、图片和脚本尚未得到运行验证。移除自定义重排不能证明已经解决所有资源缺失。

依据：https://wiki.qt.io/QtWebEngine/ChromiumVersions

没有启动或操作 Max，没有执行页面功能测试，也没有提交云端任务。背景图片缺失的具体原因（旧内核支持、资源加载失败或自定义布局副作用）仍未确认。后续若原始网页仍异常，应更换可更新的现代嵌入式浏览器方案，例如 WebView2；不要替换 Max 自带的 Qt DLL 或靠伪造 User-Agent 处理兼容性。
''',encoding='utf-8')
p=root/'docs/STUDIO-FOCUS-DISPLAY.md';text=p.read_text(encoding='utf-8');text='> 本文记录 0.4.1 的方案，其强制重排在 0.4.2 已撤回。当前行为以 [原始布局恢复](STUDIO-LAYOUT-RECOVERY.md) 为准。\n\n'+text;p.write_text(text,encoding='utf-8')
p=root/'RUNNING.md';text=p.read_text(encoding='utf-8');text+='\n## 网页布局恢复（0.4.2）\n\n上一版精简的父容器重排已撤回；默认恢复官网原始布局，点击“原网页”可关闭精简并恢复 100% 缩放。可选精简只隐藏区域，不改背景、图片与布局尺寸。若原网页仍缺图或错位，说明还需排查内核兼容或资源加载，详见 [恢复说明](docs/STUDIO-LAYOUT-RECOVERY.md)。\n';p.write_text(text,encoding='utf-8')
p=root/'scripts/build_bundle.py';text=p.read_text(encoding='utf-8').replace('root / "docs" / "STUDIO-FOCUS-DISPLAY.md"]','root / "docs" / "STUDIO-FOCUS-DISPLAY.md", root / "docs" / "STUDIO-LAYOUT-RECOVERY.md"]');p.write_text(text,encoding='utf-8')
for rel in ['PROJECT.json','contracts/features.json']:
    p=root/rel;data=json.loads(p.read_text(encoding='utf-8'));data['implementationVersion']='0.4.2'
    if rel=='PROJECT.json':
        data.update(sourceVersion='0.4.2',latestSourceLoadedInMax=False,runtimeValidated=False,sourceSyntaxChecked=True)
        data['studioFocusDisplay']={'defaultEnabled':False,'mode':'hide_only_original_layout','forcedReflowRemoved':True,'runtimeValidated':False}
        data['studioRenderingIssue']={'reported':True,'maxWebEngineFileVersion':'5.15.1.29','reportedImageFailureCauseConfirmed':False,'runtimeFixValidated':False}
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
count=0
for p in src.rglob('*.py'):
    if 'upstream_bridge' not in p.parts:ast.parse(p.read_text(encoding='utf-8-sig'),filename=str(p),feature_version=(3,10));count+=1
subprocess.run([r'C:\Program Files\nodejs\node.exe','--check',str(src/'ui/studio_focus.js')],check=True,capture_output=True)
(root/'verification/studio-layout-recovery-0.4.2.json').write_text(json.dumps({'version':'0.4.2','method':'Python AST and JavaScript syntax parsing only','pluginFiles':count,'maxOperated':False,'functionalTestsRun':False,'runtimeFixValidated':False,'reportedImageFailureCauseConfirmed':False},indent=2),encoding='utf-8')
print('Removed forced webpage reflow, restored original display by default; syntax parsed only.')
