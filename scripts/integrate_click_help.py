from pathlib import Path
root = Path(r'E:\AIPJ\TripoMaxAI/src/tripo_max_ai')
path = root / 'ui/creation.py'
text = path.read_text(encoding='utf-8-sig').replace('from ..generation_tasks import GenerationTasks', 'from ..generation_tasks import GenerationTasks\nfrom .help import help_row, help_heading')
text = text.replace('QtWidgets.QGroupBox("Tripo Studio · 原版生成与直传")', 'QtWidgets.QGroupBox()')
text = text.replace('QtWidgets.QGroupBox("在 Max 中直接创建 · Tripo OpenAPI")', 'QtWidgets.QGroupBox()')
lines = []
for line in text.splitlines():
    if 'studio_layout.addWidget(self._label("在 Studio 使用' in line:
        lines.append('        studio_layout.addWidget(help_heading("Tripo Studio", "studio"))')
    elif 'form.addWidget(self._label("使用全局账号设置' in line:
        lines.append('        form.addWidget(help_heading("AI 创建", "create"))')
    elif 'self.view_hint = ' in line or 'form.addWidget(self.view_hint)' in line or 'self.view_hint.setVisible' in line:
        continue
    else:
        lines.append(line)
text = '\n'.join(lines) + '\n'
for old, new in {
    'studio_layout.addWidget(self._button("连接 Bridge 并打开 Tripo Studio", self.open_studio))': 'studio_layout.addWidget(help_row(self._button("连接并打开 Studio", self.open_studio), "studio"))',
    'form.addWidget(self.mode)': 'form.addWidget(help_row(self.mode, lambda: "create_" + self.mode.currentData()))',
    'options.addRow("模型版本", self.version)': 'options.addRow("模型版本", help_row(self.version, "model_version"))',
    'options.addRow(self.texture)': 'options.addRow(help_row(self.texture, "create_texture"))',
    'options.addRow(self.pbr)': 'options.addRow(help_row(self.pbr, "create_texture"))',
    'options.addRow("目标面数", self.face_limit)': 'options.addRow("目标面数", help_row(self.face_limit, "face_limit"))',
    'form.addWidget(self.submit_button)': 'form.addWidget(help_row(self.submit_button, lambda: "create_" + self.mode.currentData()))',
    'form.addWidget(self._label("API 任务与结果"))': 'form.addWidget(help_heading("任务与结果", "tasks"))',
    'query_row.addWidget(self.query_button)': 'query_row.addWidget(help_row(self.query_button, "query"))',
    'query_row.addWidget(self.stop_button)': 'query_row.addWidget(help_row(self.stop_button, "stop"))',
    'form.addWidget(self.fetch_button)': 'form.addWidget(help_row(self.fetch_button, "fetch"))',
    'form.addWidget(self.convert_button)': 'form.addWidget(help_row(self.convert_button, "convert"))',
    'form.addWidget(self.apply_button)': 'form.addWidget(help_row(self.apply_button, "create_apply"))',
    '"转换 FBX（单独计费）"': '"转换 FBX"',
}.items():
    text = text.replace(old, new)
path.write_text(text, encoding='utf-8')
path = root / 'ui/processing.py'
text = path.read_text(encoding='utf-8-sig').replace('from .creation import STATUS', 'from .creation import STATUS\nfrom .help import help_row, help_heading')
a = text.index('        descriptions = {')
b = text.index('        self.prepare_button = ', a)
text = text[:a] + '        title = {Feature.UV: "智展", Feature.TEXTURE: "智绘", Feature.MOTION: "智动"}[self.feature]\n        layout.addWidget(help_heading(title, self.feature.value))\n' + text[b:]
lines = []
for line in text.splitlines():
    if any(phrase in line for phrase in ('layout.addWidget(self._label("导入结果分支可', 'layout.addWidget(self._label("结果作为独立带骨架', 'layout.addWidget(self._label("原对象应用：')):
        continue
    lines.append(line)
text = '\n'.join(lines) + '\n'
for old, new in {
    'layout.addWidget(self.prepare_button)': 'layout.addWidget(help_row(self.prepare_button, "prepare"))',
    'layout.addWidget(self.bake)': 'layout.addWidget(help_row(self.bake, "uv_bake"))',
    'layout.addWidget(self._button("生成 UV", lambda: self.submit("uv")))': 'layout.addWidget(help_row(self._button("生成 UV", lambda: self.submit("uv")), "uv"))',
    'layout.addWidget(self.guidance)': 'layout.addWidget(help_row(self.guidance, "texture_guidance"))',
    'layout.addWidget(self.texture_model)': 'layout.addWidget(help_row(self.texture_model, "texture_options"))',
    'layout.addWidget(self.quality)': 'layout.addWidget(help_row(self.quality, "texture_options"))',
    'layout.addWidget(self.pbr)': 'layout.addWidget(help_row(self.pbr, "texture_options"))',
    'layout.addWidget(self.delight)': 'layout.addWidget(help_row(self.delight, "texture_options"))',
    'layout.addWidget(self._button("生成贴图 / 材质", lambda: self.submit("texture")))': 'layout.addWidget(help_row(self._button("生成贴图 / 材质", lambda: self.submit("texture")), "texture"))',
    'layout.addWidget(self._button("1 · 检查模型是否可绑定", lambda: self.submit("rig_check")))': 'layout.addWidget(help_row(self._button("1 · 检查模型", lambda: self.submit("rig_check")), "rig_check"))',
    'layout.addWidget(self.rig_model)': 'layout.addWidget(help_row(self.rig_model, "rig"))',
    'layout.addWidget(self.rig_type)': 'layout.addWidget(help_row(self.rig_type, "rig"))',
    'layout.addWidget(self.spec)': 'layout.addWidget(help_row(self.spec, "rig"))',
    'layout.addWidget(self._button("2 · 对通过检查的模型自动绑骨", lambda: self.submit("rig")))': 'layout.addWidget(help_row(self._button("2 · 自动绑骨", lambda: self.submit("rig")), "rig"))',
    'layout.addWidget(self.animation)': 'layout.addWidget(help_row(self.animation, "retarget"))',
    'layout.addWidget(self.in_place)': 'layout.addWidget(help_row(self.in_place, "in_place"))',
    'layout.addWidget(self._button("3 · 为选定绑定结果生成动作", lambda: self.submit("retarget")))': 'layout.addWidget(help_row(self._button("3 · 生成动作", lambda: self.submit("retarget")), "retarget"))',
    'layout.addWidget(self._label("本模块任务与结果"))': 'layout.addWidget(help_heading("任务与结果", "tasks"))',
    'row.addWidget(self._button("查询 / 继续等待", self.query))': 'row.addWidget(help_row(self._button("查询 / 继续等待", self.query), "query"))',
    'row.addWidget(self._button("停止等待", self.stop_waiting))': 'row.addWidget(help_row(self._button("停止等待", self.stop_waiting), "stop"))',
    'layout.addWidget(self._button("接回提交结果未知的任务 ID…", self.recover))': 'layout.addWidget(help_row(self._button("接回已有任务…", self.recover), "recover"))',
    'layout.addWidget(self.fetch_button)': 'layout.addWidget(help_row(self.fetch_button, "fetch"))',
    'layout.addWidget(self.convert_button)': 'layout.addWidget(help_row(self.convert_button, "convert"))',
    'layout.addWidget(self.import_button)': 'layout.addWidget(help_row(self.import_button, "branch"))',
    'layout.addWidget(self.transfer_uv)': 'layout.addWidget(help_row(self.transfer_uv, "transfer_uv"))',
    'layout.addWidget(self.apply_button)': 'layout.addWidget(help_row(self.apply_button, "apply_uv" if self.feature == Feature.UV else "apply_material"))',
    '"使用当前选择 · 准备新模型输入"': '"准备当前模型"',
    '"生成 PBR（取消则生成基础贴图）"': '"生成 PBR"',
    '"复制材质时同时应用结果 UV1（会改变原 UV）"': '"同时应用结果 UV1"',
    '"原地动作（不产生根位移）"': '"原地动作"',
    '"转换为 Max FBX（单独计费）"': '"转换 FBX"',
    '"去除参考图中的光照（v3.5）"': '"去除参考光照"',
    '"文字模式可选：风格参考图 PNG / JPEG"': '"风格参考图（可选）"',
    '"文字描述（可加风格参考）"': '"文字描述"',
}.items():
    text = text.replace(old, new)
path.write_text(text, encoding='utf-8')
path = root / 'ui/account.py'
text = path.read_text(encoding='utf-8-sig').replace('from .style import STYLE', 'from .style import STYLE\nfrom .help import help_row')
text = text.replace('form.addRow("服务区域", self.region)', 'form.addRow("服务区域", help_row(self.region, "region"))').replace('form.addRow("API Key", self.key)', 'form.addRow("API Key", help_row(self.key, "account"))')
a = text.index('        note = QtWidgets.QLabel(')
b = text.index('        self.status = ', a)
text = text[:a] + text[b:]
path.write_text(text, encoding='utf-8')
path = root / 'ui/panel.py'
text = path.read_text(encoding='utf-8-sig').replace('from .account import AccountDialog', 'from .account import AccountDialog\nfrom .help import help_row')
text = text.replace('account_row.addWidget(account_button)', 'account_row.addWidget(help_row(account_button, "account"))')
path.write_text(text, encoding='utf-8')
path = root / 'bridge.py'
text = path.read_text(encoding='utf-8-sig').replace('"message": "连接后保留原版 Studio → Max 直接发送流程"', '"message": ""')
path.write_text(text, encoding='utf-8')
path = root / 'ui/creation.py'
text = path.read_text(encoding='utf-8').replace('bridge["state"] + " · " + bridge["message"]', 'bridge["state"] + (" · " + bridge["message"] if bridge["message"] else "")')
path.write_text(text, encoding='utf-8')
path = root / 'ui/style.py'
text = path.read_text(encoding='utf-8-sig').replace('QFrame[divider="true"]', '''QToolButton#TripoMaxAIHelp {{ color:{TEXT_DIM}; background:transparent; border:1px solid transparent; border-radius:4px; padding:3px; }}
QToolButton#TripoMaxAIHelp:hover {{ background:{HEADER_BG}; border-color:{BORDER}; }}
QToolButton#TripoMaxAIHelp:focus {{ border-color:{ACCENT_BLUE}; }}
QFrame[divider="true"]''')
path.write_text(text, encoding='utf-8')
