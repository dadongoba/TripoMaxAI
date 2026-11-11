from pathlib import Path
import json
root = Path(r'E:\AIPJ\TripoMaxAI')
path = root / 'src/tripo_max_ai/ui/help.py'
text = path.read_text(encoding='utf-8-sig').replace('from PySide6 import QtCore, QtGui, QtWidgets, QtSvg', 'from PySide6 import QtCore, QtGui, QtWidgets\n    try:\n        from PySide6 import QtSvg\n    except ImportError:\n        QtSvg = None')
text = text.replace('原版接收、解包、贴图和模型导入流程保留。', '')
path.write_text(text, encoding='utf-8')
for name in ('src/tripo_max_ai/__init__.py', 'src/tripo_max_ai/ui/panel.py', 'install.py', 'scripts/build_bundle.py', 'README.md', 'RUNNING.md'):
    path = root / name
    text = path.read_text(encoding='utf-8-sig').replace('0.2.1', '0.2.2')
    if name == 'RUNNING.md':
        text = text.replace('## 全局账号设置与任务', '## 功能说明\n\n主界面不常驻显示功能说明。功能、参数或操作旁的问号使用原插件图标，点击后弹出对应说明；悬停只提示查看说明。切换创建方式后，其问号内容随之变化。输入要求、费用与应用限制都可在对应问号中查看，动态任务状态仍显示在主界面。\n\n## 全局账号设置与任务')
    path.write_text(text, encoding='utf-8')
path = root / 'PROJECT.json'
data = json.loads(path.read_text(encoding='utf-8-sig'))
data.update(implementationVersion='0.2.2', sourceVersion='0.2.2', sourceSyntaxChecked=False, latestSourceLoadedInMax=False,
            helpPresentation={'trigger':'click', 'icon':'original_bridge_circle_help', 'inlineExplanations':False, 'runtimeValidated':False})
path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
