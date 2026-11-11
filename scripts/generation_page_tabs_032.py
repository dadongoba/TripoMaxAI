from pathlib import Path
import ast,json,shutil
root=Path(r'E:\AIPJ\TripoMaxAI'); src=root/'src/tripo_max_ai'
backup=root/'backups/0.3.1-before-page-type-tabs';backup.mkdir(parents=True,exist_ok=True)
for name in ['creation.py','panel.py']:shutil.copy2(src/'ui'/name,backup/name)
def edit(rel,old,new):
    path=src/rel;text=path.read_text(encoding='utf-8')
    if old not in text:raise RuntimeError('Missing marker '+rel+' '+old[:50])
    path.write_text(text.replace(old,new),encoding='utf-8')
edit('ui/creation.py','class CreationWidget(QtWidgets.QWidget):\n','class CreationWidget(QtWidgets.QWidget):\n    generationPageChanged = QtCore.Signal(str)\n\n')
edit('ui/creation.py','        self._active_category = "H"','        self._active_category = "H"\n        self._last_model_category = "H"')
edit('ui/creation.py','(("高精度模型", "H"), ("智能拓扑网格", "P"), ("生成图片", "image"))','(("高精度模型", "H"), ("智能拓扑网格", "P"))')
edit('ui/creation.py','        form.addWidget(help_row(self.category, "generation_types"))','        self.category_row = help_row(self.category, "generation_types")\n        form.addWidget(self.category_row)')
edit('ui/creation.py','    def _category_changed(self, *_):','''    def set_generation_page(self, page):
        self.set_generation_type("image" if page == "image" else self._last_model_category)

    def set_generation_type(self, category):
        if category not in {"H", "P", "image"}:
            raise WorkflowError("未知生成页面")
        if category != self._active_category:
            self._category_changed(category)

    def _category_changed(self, category=None):''')
edit('ui/creation.py','        category = self.category.tabData(self.category.currentIndex())\n        self._active_category = category','''        if not isinstance(category, str):
            category = self.category.tabData(self.category.currentIndex())
        self._active_category = category
        self.category_row.setVisible(category != "image")
        if category in {"H", "P"}:
            self._last_model_category = category
            self.category.blockSignals(True)
            self.category.setCurrentIndex(0 if category == "H" else 1)
            self.category.blockSignals(False)''')
edit('ui/creation.py','        self._mode_changed()\n        self._model_changed()','        self._mode_changed()\n        self._model_changed()\n        self.generationPageChanged.emit(category)')
edit('ui/creation.py','        self.category.setCurrentIndex(0 if category == "H" else 1)','        self.set_generation_type(category)')
# The previous replacement also sees the deliberately blocked tab update; keep that internal update direct.
p=src/'ui/creation.py';text=p.read_text(encoding='utf-8');text=text.replace('            self.category.blockSignals(True)\n            self.set_generation_type(category)\n            self.category.blockSignals(False)','            self.category.blockSignals(True)\n            self.category.setCurrentIndex(0 if category == "H" else 1)\n            self.category.blockSignals(False)');p.write_text(text,encoding='utf-8')
edit('ui/panel.py','self.creation.category.currentChanged.connect(self._sync_creation_navigation)','self.creation.generationPageChanged.connect(self._sync_creation_navigation)')
edit('ui/panel.py','''            if view == "image":
                self.creation.category.setCurrentIndex(2)
            elif self.creation._active_category == "image":
                self.creation.category.setCurrentIndex(0)''','            self.creation.set_generation_page(view)')
for rel in ['src/tripo_max_ai/__init__.py','scripts/build_bundle.py','install.py','README.md','RUNNING.md']:
    p=root/rel;p.write_text(p.read_text(encoding='utf-8').replace('0.3.1','0.3.2'),encoding='utf-8')
for rel in ['PROJECT.json','contracts/features.json']:
    p=root/rel;data=json.loads(p.read_text(encoding='utf-8'));data['implementationVersion']='0.3.2'
    if rel=='PROJECT.json':data.update(sourceVersion='0.3.2',latestSourceLoadedInMax=False,runtimeValidated=False,sourceSyntaxChecked=True,generationNavigation={'image':'no_type_switch_row','model':['H','P'],'modelFamilyRemembered':True})
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
p=root/'RUNNING.md';text=p.read_text(encoding='utf-8');text+='\n## 生成页类型栏\n\n图片页不显示类型切换栏及其问号；模型页仅显示高精度模型（H）、智能拓扑网格（P）。两页从左侧导航切换，返回模型页时保留上次 H / P 选择。下载图片的“用于高精度模型 / 智能拓扑网格”按钮仍会切到对应模型类型并填入参考图。\n';p.write_text(text,encoding='utf-8')
count=0
for p in src.rglob('*.py'):
    if 'upstream_bridge' not in p.parts:
        ast.parse(p.read_text(encoding='utf-8-sig'),filename=str(p),feature_version=(3,10));count+=1
(root/'verification/generation-page-tabs-0.3.2.json').write_text(json.dumps({'version':'0.3.2','method':'AST syntax parsing only','pluginFiles':count,'maxOperated':False,'functionalTestsRun':False,'cloudRequestsSent':False,'runtimeValidated':False},indent=2),encoding='utf-8')
print('Updated image/model page navigation. Syntax parsed; no Max or cloud execution.')
