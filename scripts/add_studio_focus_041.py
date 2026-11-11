from pathlib import Path
import shutil
root=Path(r'E:\AIPJ\TripoMaxAI');src=root/'src/tripo_max_ai'
backup=root/'backups/0.4.0-before-studio-focus';backup.mkdir(parents=True,exist_ok=True)
shutil.copy2(src/'ui/studio_web.py',backup/'studio_web.py')
p=src/'ui/studio_web.py';text=p.read_text(encoding='utf-8')
def change(old,new):
    global text
    if old not in text:raise RuntimeError('Missing '+old[:70])
    text=text.replace(old,new)
change('from .help import help_row','from .help import help_row, HelpButton')
change('        tools.addStretch()\n        tools.addWidget(help_row(QtWidgets.QLabel("Studio"),"embedded_studio"))','''        self.focus_mode = QtWidgets.QCheckBox("精简显示")
        self.focus_mode.setChecked(self.preferences.value("studioFocusMode",True,type=bool))
        self.focus_mode.toggled.connect(self._focus_changed)
        tools.addWidget(self.focus_mode)
        tools.addWidget(HelpButton("studio_focus"))
        tools.addStretch()
        tools.addWidget(HelpButton("embedded_studio"))''')
change('        owner = self\n','        self._script_type = widgets.QWebEngineScript if hasattr(widgets,"QWebEngineScript") else core.QWebEngineScript\n        owner = self\n')
change('            view.setPage(page)\n            page.settings()', '            view.setPage(page)\n            self._install_focus_script(page)\n            page.settings()')
change('    def current_view(self):','''    def _install_focus_script(self,page):
        script_type = self._script_type
        script = script_type()
        script.setName("TripoMaxAI.StudioFocusDisplay")
        script.setInjectionPoint(script_type.DocumentReady)
        script.setWorldId(script_type.ApplicationWorld)
        script.setRunsOnSubFrames(False)
        source = Path(__file__).with_name("studio_focus.js").read_text(encoding="utf-8-sig")
        script.setSourceCode(source.replace("__DEFAULT_FOCUS__","true" if self.focus_mode.isChecked() else "false"))
        page.scripts().insert(script)

    def _focus_changed(self,checked):
        self.preferences.setValue("studioFocusMode",bool(checked))
        for region in self._views:
            self._apply_focus(region)

    def _apply_focus(self,region):
        view = self._views.get(region)
        if self._disposed or view is None:
            return
        enabled = "true" if self.focus_mode.isChecked() else "false"
        code = "window.__tripoMaxFocusDisplay ? window.__tripoMaxFocusDisplay.setEnabled(" + enabled + ") : {ready:false}"
        view.page().runJavaScript(code,self._script_type.ApplicationWorld,
                                  lambda result,r=region:self._focus_result(r,result))

    def _focus_result(self,region,result):
        if self._disposed or region != self.region.currentData() or not isinstance(result,dict):
            return
        if result.get("reason") == "structure_changed":
            self.status.setText("官网结构尚未匹配精简规则，已保留完整网页；可关闭精简显示后继续使用")
        elif result.get("active"):
            self.status.setText("精简视图已应用；模型直传使用 DCC Bridge")
        elif result.get("reason") == "full_view":
            self.status.setText("已恢复完整网页")

    def current_view(self):''')
change('        self.status.setText(self._load_error or "网页已加载；在 Studio 中连接 DCC Bridge，完成后发送到 3ds Max")','        self.status.setText(self._load_error or "网页已加载；在 Studio 中连接 DCC Bridge，完成后发送到 3ds Max")\n        if ok:\n            self._apply_focus(region)')
change('            self.address.setText(url.toString())','            self.address.setText(url.toString())\n            self._apply_focus(region)')
p.write_text(text,encoding='utf-8')
p=src/'ui/help.py';text=p.read_text(encoding='utf-8');text=text.replace('TOPICS = {','''TOPICS = {
    "studio_focus": ("Studio 精简显示", "默认保留 3D 工作台操作面板、生成历史所在资产区、登录 / 账号入口，以及模型直传必要的 DCC Bridge 控件；隐藏中央三维画布、全站导航、方案推广及 App 入口。\\n\\n窄窗口中历史区位于工作台下方，放大后并排显示。取消精简显示可立即恢复完整网页，不刷新、不重新登录。\\n\\n规则只调整官网工作区的显示，不删除画布、不改模型或账号权限；登录弹窗、文件选择、通知与 Cookie 选择保持原样。隐藏画布可能影响依赖三维选择或画笔的操作，这时可临时恢复完整网页。官网结构变化未匹配时保留完整页面并提示。"),''');p.write_text(text,encoding='utf-8')
p=root/'scripts/build_bundle.py';text=p.read_text(encoding='utf-8').replace('".pyi", ".c"','".pyi", ".c", ".js"');p.write_text(text,encoding='utf-8')
print('Added isolated, reversible Studio display adapter based on observed page structure.')
