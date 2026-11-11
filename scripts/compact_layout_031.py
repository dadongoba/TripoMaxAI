from pathlib import Path
import ast, json, shutil
root=Path(r'E:\AIPJ\TripoMaxAI'); src=root/'src/tripo_max_ai'
backup=root/'backups/0.3.0-before-compact-layout'
for name in ['creation.py','processing.py','mesh.py','studio.py','studio_tool.py','panel.py','style.py']:
    dest=backup/name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src/'ui'/name,dest)
for name in ['creation.py','processing.py','mesh.py','studio.py','studio_tool.py']:
    path=src/'ui'/name; text=path.read_text(encoding='utf-8')
    text=text.replace('layout.setSpacing(12)','layout.setSpacing(6)')
    text=text.replace('self.prompt.setFixedHeight(100)','self.prompt.setFixedHeight(76)').replace('self.prompt.setFixedHeight(84)','self.prompt.setFixedHeight(72)')
    text=text.replace('preview.setMinimumHeight(132)','preview.setMinimumHeight(96)').replace('preview.setMinimumHeight(100)','preview.setMinimumHeight(76)')
    text=text.replace('self.target.setMinimumHeight(110)','self.target.setMinimumHeight(40)').replace('self.status.setMinimumHeight(200)','self.status.setMinimumHeight(64)')
    text=text.replace('setMinimumHeight(40)','setMinimumHeight(36)')
    # Keep short forms at the top; spare height must not be distributed between controls.
    marker='layout.setContentsMargins(0, 0, 0, 0)' if 'layout.setContentsMargins(0, 0, 0, 0)' in text else 'layout.setContentsMargins(0,0,0,0)'
    text=text.replace(marker,marker+'\n        layout.setAlignment(QtCore.Qt.AlignTop)',1)
    path.write_text(text,encoding='utf-8')
p=src/'ui/panel.py';text=p.read_text(encoding='utf-8').replace('layout.setContentsMargins(8,8,8,8)','layout.setContentsMargins(6,6,6,6)').replace('layout.setSpacing(8)','layout.setSpacing(5)').replace('body.setSpacing(8)','body.setSpacing(5)').replace('self.tabs.setFixedWidth(80)','self.tabs.setFixedWidth(74)').replace('QtCore.QSize(76,48)','QtCore.QSize(70,36)').replace('self.footer_stack.setFixedHeight(56','self.footer_stack.setFixedHeight(44').replace('root.setMinimumHeight(640)','root.setMinimumHeight(560)').replace('self.resize(480,900)','self.resize(460,800)')
old='''        for key,widget in self.widgets.items():
            self.widget_indices[key] = self.stack.addWidget(widget)'''
new='''        for key,widget in self.widgets.items():
            # Qt defaults add margins independently to every nested form/card.
            # Cap those defaults while retaining existing zero-margin help rows.
            for child_layout in widget.findChildren(QtWidgets.QLayout):
                margins = child_layout.contentsMargins()
                child_layout.setContentsMargins(*(max(0,min(value,5)) for value in
                    (margins.left(),margins.top(),margins.right(),margins.bottom())))
                if isinstance(child_layout,QtWidgets.QFormLayout):
                    child_layout.setHorizontalSpacing(6)
                    child_layout.setVerticalSpacing(4)
                else:
                    spacing = child_layout.spacing()
                    child_layout.setSpacing(5 if spacing < 0 else min(spacing,5))
            self.widget_indices[key] = self.stack.addWidget(widget)'''
if old not in text: raise RuntimeError('Panel layout marker missing')
text=text.replace(old,new);p.write_text(text,encoding='utf-8')
p=src/'ui/style.py';text=p.read_text(encoding='utf-8').replace('padding:6px 8px','padding:4px 6px').replace('padding:6px 10px','padding:4px 8px').replace('padding:9px 10px','padding:6px 8px').replace('padding:9px 5px','padding:6px 4px').replace('margin-top:10px; padding:10px 6px 6px','margin-top:7px; padding:6px 4px 4px').replace('padding:4px 0','padding:2px 0').replace('border-radius:18px; padding:9px 12px','border-radius:16px; padding:6px 10px')
p.write_text(text,encoding='utf-8')
for relative in ['src/tripo_max_ai/__init__.py','scripts/build_bundle.py','install.py','README.md','RUNNING.md']:
    p=root/relative;p.write_text(p.read_text(encoding='utf-8').replace('0.3.0','0.3.1'),encoding='utf-8')
p=root/'RUNNING.md';text=p.read_text(encoding='utf-8');text+='\n## 0.3.1 布局调整\n\n页面间距缩至 6 px，嵌套布局边距最多 5 px，表单行间距 4 px；缩小模型空白输入区与侧栏行高。页面内容靠上排列，不因窗口变高而拉开控件间距。保留底部固定主按钮、问号对齐与图片预览。未操作 Max，外观由用户手动确认。\n';p.write_text(text,encoding='utf-8')
for relative in ['PROJECT.json','contracts/features.json']:
    p=root/relative;data=json.loads(p.read_text(encoding='utf-8'));data['implementationVersion']='0.3.1'
    if relative=='PROJECT.json':
        data.update(sourceVersion='0.3.1',latestSourceLoadedInMax=False,runtimeValidated=False,sourceSyntaxChecked=True)
        data['compactLayout']={'pageSpacing':6,'nestedMarginsMax':5,'formRowSpacing':4,'navigationRowHeight':36,'footerHeight':44,'alignment':'top'}
    p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
count=0
for path in src.rglob('*.py'):
    if 'upstream_bridge' in path.parts:continue
    ast.parse(path.read_text(encoding='utf-8-sig'),filename=str(path),feature_version=(3,10));count+=1
for rel in ['install.py','scripts/build_bundle.py']:
    ast.parse((root/rel).read_text(encoding='utf-8-sig'),feature_version=(3,10))
(root/'verification/compact-layout-0.3.1.json').write_text(json.dumps({'version':'0.3.1','method':'AST syntax parsing only','pluginFiles':count,'maxOperated':False,'functionalTestsRun':False,'cloudRequestsSent':False,'runtimeValidated':False},indent=2),encoding='utf-8')
print('Compact layout source updated; syntax parsed. No Max or cloud execution.')
