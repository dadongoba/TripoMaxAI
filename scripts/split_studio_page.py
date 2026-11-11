from pathlib import Path
import json
root = Path(r'E:\AIPJ\TripoMaxAI')
path = root / 'src/tripo_max_ai/ui/help.py'
text = path.read_text(encoding='utf-8-sig')
text = text.replace('    layout.addWidget(widget, 1)\n    layout.addWidget(HelpButton(topic, row), 0, QtCore.Qt.AlignTop)', '    layout.addWidget(widget, 1, QtCore.Qt.AlignVCenter)\n    layout.addWidget(HelpButton(topic, row), 0, QtCore.Qt.AlignVCenter)')
path.write_text(text, encoding='utf-8')
path = root / 'src/tripo_max_ai/ui/creation.py'
text = path.read_text(encoding='utf-8-sig').replace('from ..bridge import BridgeAdapter\n', '').replace('        self.bridge = BridgeAdapter()\n', '')
a = text.index('        studio = QtWidgets.QGroupBox()')
b = text.index('        api = QtWidgets.QGroupBox()', a)
text = text[:a] + text[b:]
a = text.index('    def open_studio(self):')
b = text.index('    def _api_key(', a)
text = text[:a] + text[b:]
text = '\n'.join(line for line in text.splitlines() if not any(token in line for token in ('bridge = self.bridge.snapshot()', 'self.bridge_label.setText(', 'self.bridge_progress.setValue(', 'self.bridge.close()'))) + '\n'
text = text.replace('Creation UI: original Studio Bridge plus native text/image/multiview requests.', 'Native text/image/multiview creation. Studio has its own page.')
path.write_text(text, encoding='utf-8')
path = root / 'src/tripo_max_ai/ui/panel.py'
text = path.read_text(encoding='utf-8-sig').replace('from .creation import CreationWidget', 'from .creation import CreationWidget\nfrom .studio import StudioWidget')
text = text.replace('        for feature in Feature:\n            self.tabs.addTab(LABELS[feature])', '        self.page_keys = [*list(Feature), "studio"]\n        for page in self.page_keys:\n            self.tabs.addTab("Tripo Studio" if page == "studio" else LABELS[page])')
text = text.replace('        scroll.setWidget(self.stack)', '        self.studio = StudioWidget()\n        self.widgets["studio"] = self.studio\n        self.stack.addWidget(self.studio)\n        scroll.setWidget(self.stack)')
text = text.replace('self.feature = list(Feature)[index]', 'self.feature = self.page_keys[index]')
text = text.replace('self.tabs.setCurrentIndex(list(Feature).index(feature))', 'self.tabs.setCurrentIndex(self.page_keys.index(feature))')
path.write_text(text, encoding='utf-8')
# Internal feature IDs and existing task data stay unchanged; only visible labels change.
paths = [p for p in (root / 'src/tripo_max_ai').rglob('*.py') if 'upstream_bridge' not in p.parts]
paths += list((root / 'docs').glob('*.md'))
paths += [root / 'README.md', root / 'RUNNING.md', root / 'contracts/features.json', root / 'scripts/verify_project.py']
for path in paths:
    text = path.read_text(encoding='utf-8-sig')
    for old, new in (('智展', '展UV'), ('智绘', '贴图'), ('智动', '动画')):
        text = text.replace(old, new)
    path.write_text(text, encoding='utf-8')
for name in ('src/tripo_max_ai/__init__.py', 'src/tripo_max_ai/ui/panel.py', 'install.py', 'scripts/build_bundle.py', 'README.md', 'RUNNING.md'):
    path = root / name
    text = path.read_text(encoding='utf-8-sig').replace('0.2.2', '0.2.3')
    if name == 'RUNNING.md':
        text = text.replace('## AI 创建', '## 页面组织\n\n导航页为：AI 创建、展UV、贴图、动画、Tripo Studio。Studio 的连接、状态、进度和 Bridge 设置都集中在独立 Studio 页；AI 创建页只保留 Max 内直接创建。问号与相邻控件垂直居中对齐，仍然仅点击后显示说明。\n\n## AI 创建', 1)
    path.write_text(text, encoding='utf-8')
path = root / 'PROJECT.json'
data = json.loads(path.read_text(encoding='utf-8-sig'))
data.update(implementationVersion='0.2.3', sourceVersion='0.2.3', sourceSyntaxChecked=False, latestSourceLoadedInMax=False,
            navigationPages=['AI 创建', '展UV', '贴图', '动画', 'Tripo Studio'], helpAlignment='vertical_center_with_control')
path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
