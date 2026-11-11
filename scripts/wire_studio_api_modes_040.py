from pathlib import Path
root=Path(r'E:\AIPJ\TripoMaxAI');src=root/'src/tripo_max_ai'
def edit(rel,old,new):
    p=src/rel;text=p.read_text(encoding='utf-8')
    if old not in text:raise RuntimeError('Missing marker '+rel+' '+old[:65])
    p.write_text(text.replace(old,new),encoding='utf-8')
edit('ui/panel.py','from .studio import StudioWidget','from .studio import StudioWidget\nfrom .studio_web import StudioWebWidget')
edit('ui/panel.py','        account_row = QtWidgets.QHBoxLayout()','''        self.workspace_preferences = QtCore.QSettings("TripoMaxAI", "Workspace")
        self.workspace_mode = QtWidgets.QTabBar()
        self.workspace_mode.setExpanding(True)
        self.workspace_mode.addTab("Studio 模式")
        self.workspace_mode.addTab("API 模式")
        self.workspace_mode.setCurrentIndex(0 if self.workspace_preferences.value("interfaceMode", "api") == "studio" else 1)
        layout.addWidget(help_row(self.workspace_mode,"workspace_modes"))
        self.api_account = QtWidgets.QWidget()
        account_row = QtWidgets.QHBoxLayout(self.api_account)
        account_row.setContentsMargins(0,0,0,0)''')
edit('ui/panel.py','        layout.addLayout(account_row)','        layout.addWidget(self.api_account)')
edit('ui/panel.py','StudioToolWidget("upscale",self.studio.open_studio)','StudioToolWidget("upscale",self._open_embedded_studio)')
edit('ui/panel.py','StudioToolWidget("pbr",self.studio.open_studio,self._open_pbr_texture)','StudioToolWidget("pbr",self._open_embedded_studio,self._open_pbr_texture)')
edit('ui/panel.py','self.widgets[Feature.REPAINT].studio_open = self.studio.open_studio','self.widgets[Feature.REPAINT].studio_open = self._open_embedded_studio')
edit('ui/panel.py','("绑定",Feature.MOTION,"rig"),("动画",Feature.MOTION,"retarget"),\n                      ("Studio","studio",None)]','("绑定",Feature.MOTION,"rig"),("动画",Feature.MOTION,"retarget")]')
edit('ui/panel.py','        layout.addLayout(body,1)','''        self.api_workspace = QtWidgets.QWidget()
        self.api_workspace.setLayout(body)
        self.embedded_studio = StudioWebWidget(self.studio.bridge,self.service.root,
                                              self._expand_studio,self.service.accounts.region)
        self.workspace = QtWidgets.QStackedWidget()
        self.workspace.addWidget(self.embedded_studio)
        self.workspace.addWidget(self.api_workspace)
        layout.addWidget(self.workspace,1)''')
edit('ui/panel.py','        self.tabs.setCurrentRow(1)\n','        self.tabs.setCurrentRow(1)\n        self.workspace_mode.currentChanged.connect(self._workspace_mode_changed)\n        self._workspace_mode_changed(self.workspace_mode.currentIndex())\n')
edit('ui/panel.py','    def _sync_creation_navigation(self,*_):','''    def _workspace_mode_changed(self,index):
        studio = index == 0
        self.workspace.setCurrentIndex(index)
        self.api_account.setVisible(not studio)
        self.workspace_preferences.setValue("interfaceMode","studio" if studio else "api")
        for page,is_active in ((self.embedded_studio,studio),(self.api_workspace,not studio)):
            policy = page.sizePolicy()
            policy.setHorizontalPolicy(QtWidgets.QSizePolicy.Preferred if is_active else QtWidgets.QSizePolicy.Ignored)
            policy.setVerticalPolicy(QtWidgets.QSizePolicy.Preferred if is_active else QtWidgets.QSizePolicy.Ignored)
            page.setSizePolicy(policy)
        if studio:
            self.embedded_studio.activate()

    def _open_embedded_studio(self):
        if self.workspace_mode.currentIndex() == 0:
            self.embedded_studio.activate()
        else:
            self.workspace_mode.setCurrentIndex(0)

    def _expand_studio(self):
        self.setFloating(True)
        self.resize(1280,900)
        self.show()
        self.raise_()

    def _sync_creation_navigation(self,*_):''')
edit('ui/panel.py','        self.footer_stack.setFixedHeight(44 if hasattr(widget, "footer") else 0)','        self.footer_stack.setFixedHeight(80 if self.feature == Feature.CREATE else 44 if hasattr(widget, "footer") else 0)')
edit('ui/panel.py','        for widget in self.widgets.values():\n            widget.dispose()','        self.embedded_studio.dispose()\n        for widget in self.widgets.values():\n            widget.dispose()')
# Ensure API click feedback remains visible next to its pinned action button.
edit('ui/creation.py','        self.footer = help_row(self.submit_button, lambda: "create_" + self.mode.currentData())','''        self.footer = QtWidgets.QWidget()
        footer_layout = QtWidgets.QVBoxLayout(self.footer)
        footer_layout.setContentsMargins(0,0,0,0)
        footer_layout.setSpacing(3)
        self.footer_status = self._label("等待创建任务")
        self.footer_status.setMaximumHeight(32)
        self.footer_status.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        footer_layout.addWidget(self.footer_status)
        self.footer_progress = QtWidgets.QProgressBar()
        self.footer_progress.setTextVisible(False)
        self.footer_progress.setFixedHeight(2)
        footer_layout.addWidget(self.footer_progress)
        footer_layout.addWidget(help_row(self.submit_button, lambda: "create_" + self.mode.currentData()))''')
p=src/'ui/creation.py';text=p.read_text(encoding='utf-8').replace('self.status.setText(','self._set_status(');p.write_text(text,encoding='utf-8')
edit('ui/creation.py','    def _guard(self, fn):\n        try:\n            fn()\n        except Exception as exc:\n            self._set_status(str(exc))','''    def _set_status(self, message):
        self.status.setText(message)
        self.footer_status.setText(message)
        self.footer_status.setToolTip(message)

    def _show_error(self, exc):
        message = str(exc) or type(exc).__name__
        self._set_status(message)
        QtWidgets.QMessageBox.warning(self,"TripoMaxAI · 请求未完成",message)

    def _guard(self, fn):
        try:
            fn()
        except Exception as exc:
            self._show_error(exc)''')
edit('ui/creation.py','''        future = self._executor.submit(function)
        future.add_done_callback(lambda result: self._done.put((action, result)))''','''        self.footer_progress.setRange(0,0)
        try:
            future = self._executor.submit(function)
        except Exception:
            self.busy = False
            self.submit_button.setEnabled(True)
            self.footer_progress.setRange(0,100)
            raise
        future.add_done_callback(lambda result: self._done.put((action, result)))''')
edit('ui/creation.py','        self.progress.setValue(int(record.get("progress") or 0))','        self.progress.setValue(int(record.get("progress") or 0))\n        if not self.busy:\n            self.footer_progress.setRange(0,100)\n            self.footer_progress.setValue(int(record.get("progress") or 0))')
edit('ui/creation.py','            self.submit_button.setEnabled(True)\n            try:\n                record = future.result()','            self.submit_button.setEnabled(True)\n            self.footer_progress.setRange(0,100)\n            try:\n                record = future.result()')
edit('ui/creation.py','                self._set_status(STATUS.get(record["status"], record["status"]) + " · " + (record.get("task_id") or ""))','                message = STATUS.get(record["status"], record["status"]) + " · " + (record.get("task_id") or "")\n                if record.get("error"):\n                    message += " · " + str(record["error"])\n                self._set_status(message)')
edit('ui/creation.py','''            except Exception as exc:
                self.poll_timer.stop()
                self.reload_tasks()
                self._set_status(str(exc))''','''            except Exception as exc:
                self.poll_timer.stop()
                # A malformed local task must not swallow the original request error.
                try:
                    self.reload_tasks()
                except Exception:
                    pass
                self._show_error(exc)''')
p=src/'ui/help.py';text=p.read_text(encoding='utf-8');text=text.replace('TOPICS = {','''TOPICS = {
    "workspace_modes": ("Studio 模式与 API 模式", "Studio 模式在插件内加载 Tripo 官网，通过原版 Bridge 连接并把模型发送回 Max；登录、订阅与积分由 Studio 管理。\\n\\nAPI 模式保留现有 Max 工作流，统一使用全局国内 / 国际 API Key。两种模式独立计费，切换模式不会取消已经提交的云端任务。页面与任务状态保留，重启后记住上次模式。"),
    "embedded_studio": ("内嵌 Tripo Studio", "选择国内 / 国际 Studio，直接在内嵌页面登录和操作。浏览器 Cookie 与缓存按站点保存在插件数据目录 studio_browser 中，不随安装包分发；不会把 API Key 发送到网页，也不复用外部浏览器登录状态。\\n\\n点击放大可将插件浮动为大窗口。登录新窗口在插件内打开；文件上传使用网页原生选择框，下载会询问保存位置。模型直传使用网页 DCC Bridge 的原有连接和发送动作；普通网页下载不自动导入 Max。\\n\\n若 Max 自带浏览器内核无法加载页面或登录，可明确点击在浏览器打开；外部登录不会自动同步到内嵌页面。证书校验、浏览器沙箱和系统设置保持默认。"),''')
text=text.replace('这些入口通过原版 Bridge 连接并打开 Studio','这些入口切到内嵌 Studio 模式，通过原版 Bridge 连接官网')
p.write_text(text,encoding='utf-8')
print('Connected Studio/API mode selector and pinned API request/error feedback.')
