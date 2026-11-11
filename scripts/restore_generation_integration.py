from pathlib import Path
root = Path(r'E:\AIPJ\TripoMaxAI')
panel_path = root / 'src/tripo_max_ai/ui/panel.py'
text = panel_path.read_text(encoding='utf-8-sig')
text = text.replace('from .style import STYLE', 'from .style import STYLE\nfrom .creation import CreationWidget')
text = text.replace('root.setMinimumWidth(360)', 'root.setMinimumWidth(360)\n        root.setMinimumHeight(680)')
text = text.replace('layout.setSpacing(16)', 'layout.setSpacing(10)')
text = text.replace('logo.setFixedHeight(80)', 'logo.setFixedHeight(60)')
text = text.replace('scroll.setWidgetResizable(True)', 'scroll.setWidgetResizable(True)\n        scroll.setMinimumHeight(320)')
text = text.replace('        self.target_label = self._label("目标：新模型")', '        self.creation = CreationWidget(self.service, self._select_creation, content)\n        form.addWidget(self.creation)\n        self.target_label = self._label("目标：新模型")')
text = text.replace('        row.addWidget(self._button("复制描述", self.copy_prompt))', '        self.copy_button = self._button("复制描述", self.copy_prompt)\n        row.addWidget(self.copy_button)')
text = text.replace('        form.addWidget(self._label("当前结果"))', '        self.results_label = self._label("当前结果")\n        form.addWidget(self.results_label)')
text = text.replace('    def _current(self):', '    def _select_creation(self, operation_id):\n        self.active[Feature.CREATE] = operation_id\n        self.refresh()\n\n    def _current(self):')
text = text.replace('        self.studio_button.setVisible(feature == Feature.CREATE)', '        self.studio_button.setVisible(False)\n        self.creation.setVisible(feature == Feature.CREATE)\n        for widget in (self.prompt, self.new_button, self.copy_button, self.receive_button, self.results_label, self.candidates, self.apply_button, self.target_label, self.mode_label):\n            widget.setVisible(feature != Feature.CREATE)')
text = text.replace('        self.timer.stop()\n        self._executor.shutdown', '        self.timer.stop()\n        self.creation.dispose()\n        self._executor.shutdown')
panel_path.write_text(text, encoding='utf-8')
host_path = root / 'src/tripo_max_ai/host.py'
text = host_path.read_text(encoding='utf-8-sig')
text = text.replace('            return {"handles": [int(self.rt.getHandleByAnim(n)) for n in created]', '            # Preserve the original Bridge PBR patcher unchanged.\n            from .upstream_bridge.core.model_loader import ModelImporter\n            ModelImporter._apply_pbr_textures(path, created)\n            return {"handles": [int(self.rt.getHandleByAnim(n)) for n in created]')
host_path.write_text(text, encoding='utf-8')
build_path = root / 'scripts/build_bundle.py'
text = build_path.read_text(encoding='utf-8-sig')
text = text.replace('p.suffix in {".py", ".png"}', 'p.suffix in {".py", ".png", ".svg", ".ms", ".typed", ".pyi", ".c"}')
build_path.write_text(text, encoding='utf-8')
doc_path = root / 'docs/01-product-workflows.md'
text = doc_path.read_text(encoding='utf-8-sig')
text = text.replace('将移动端各制作阶段需要 AI 的部分接入 Max', '围绕 Tripo 的 AI 能力与 3ds Max 的制作环境设计独立插件')
doc_path.write_text(text, encoding='utf-8')
