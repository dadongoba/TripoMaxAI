from pathlib import Path
root = Path(r'E:\AIPJ\TripoMaxAI/src/tripo_max_ai')
path = root / 'providers.py'
text = path.read_text(encoding='utf-8-sig').replace('from .domain import WorkflowError', 'from .domain import WorkflowError\nfrom .account import REGIONS, resolve_credential')
text = text.replace('def __init__(self, key, transport=None):\n        if not key or any(c in key for c in "\\r\\n"):\n            raise WorkflowError("请配置有效的 Tripo API Key")\n        self._key = key', 'def __init__(self, key, transport=None, region=None):\n        self._key, self.region = resolve_credential(key, region)\n        self.BASE = REGIONS[self.region]["v2"]')
path.write_text(text, encoding='utf-8')
path = root / 'processing.py'
text = path.read_text(encoding='utf-8-sig').replace('from .domain import WorkflowError', 'from .domain import WorkflowError\nfrom .account import REGIONS, resolve_credential')
text = text.replace('def __init__(self, key):\n        if not key or any(c in key for c in "\\r\\n"):\n            raise WorkflowError("请填写有效的 Tripo API Key")\n        self._key = key', 'def __init__(self, key, region=None):\n        self._key, self.region = resolve_credential(key, region)\n        self.BASE = REGIONS[self.region]["v3"]')
path.write_text(text, encoding='utf-8')
path = root / 'service.py'
text = path.read_text(encoding='utf-8-sig').replace('from .store import Store', 'from .store import Store\nfrom .account import AccountSettings')
text = text.replace('        self.session_api_key = ""', '        self.accounts = AccountSettings()')
path.write_text(text, encoding='utf-8')
path = root / 'generation_tasks.py'
text = path.read_text(encoding='utf-8-sig').replace('from .providers import SubmissionUnknown', 'from .providers import SubmissionUnknown\nfrom .account import resolve_credential')
text = text.replace('class GenerationTasks:\n', 'class GenerationTasks:\n    CLIENT = GenerationClient\n\n    def _client(self, credential, record=None):\n        _, supplied_region = resolve_credential(credential)\n        requested = record.get("region", "ov") if record is not None else supplied_region\n        if requested != supplied_region:\n            credential = self.service.accounts.credential(requested)\n        return self.CLIENT(credential)\n\n')
text = text.replace('"task_id": None}', '"task_id": None, "region": resolve_credential(key)[1]}', 1)
text = text.replace('GenerationClient(key).generate', 'self._client(key, record).generate')
text = text.replace('GenerationClient(key).task', 'self._client(key, record).task')
text = text.replace('"parent": task, "status": "submitting", "progress": 0, "task_id": None}', '"parent": task, "status": "submitting", "progress": 0, "task_id": None, "region": record.get("region", "ov")}')
text = text.replace('GenerationClient(key).convert_fbx', 'self._client(key, record).convert_fbx')
path.write_text(text, encoding='utf-8')
path = root / 'processing_tasks.py'
text = path.read_text(encoding='utf-8-sig').replace('from .providers import SubmissionUnknown', 'from .providers import SubmissionUnknown\nfrom .account import resolve_credential')
text = text.replace('class ProcessingTasks(GenerationTasks):', 'class ProcessingTasks(GenerationTasks):\n    CLIENT = ProcessingClient')
text = text.replace('    def _start(self, record, key, build):\n        self._save(record)', '    def _start(self, record, key, build):\n        record.setdefault("region", resolve_credential(key)[1])\n        self._save(record)')
text = text.replace('client = ProcessingClient(key)', 'client = self._client(key, record)')
text = text.replace('ProcessingClient(key).task', 'self._client(key, record).task')
text = text.replace('"task_id": None, "options": options, "parent": parent_id}', '"task_id": None, "options": options, "parent": parent_id,\n                  "region": parent.get("region", "ov") if parent else resolve_credential(key)[1]}')
text = text.replace('"status": "submitting", "progress": 0, "task_id": None, "preview": parent.get("preview")}', '"status": "submitting", "progress": 0, "task_id": None, "preview": parent.get("preview"), "region": parent.get("region", "ov")}')
path.write_text(text, encoding='utf-8')
for filename in ('ui/creation.py', 'ui/processing.py'):
    path = root / filename
    text = path.read_text(encoding='utf-8-sig')
    start = text.index('        self.key = QtWidgets.QLineEdit()')
    end_marker = '        form.addWidget(self.key)' if filename.endswith('creation.py') else '        layout.addWidget(self.key)'
    end = text.index(end_marker, start) + len(end_marker)
    text = text[:start] + text[end:]
    start = text.index('    def _api_key(self):')
    end = text.index('\n    def ', start + 10)
    text = text[:start] + '    def _api_key(self, region=None):\n        return self.service.accounts.credential(region)\n' + text[end:]
    text = text.replace('key, record = self._api_key(), self.current()', 'record = self.current()\n        key = self._api_key(record.get("region", "ov"))')
    text = text.replace('        self.key.clear()\n', '')
    text = text.replace('from ..domain import Feature', 'from ..account import REGIONS\nfrom ..domain import Feature')
    # Display the source region on each historic task.
    text = text.replace(' + " · " + record["id"][:6], record["id"])', ' + " · " + REGIONS[record.get("region", "ov")]["label"] + " · " + record["id"][:6], record["id"])')
    if filename.endswith('processing.py'):
        text = text.replace('key = self._api_key()\n            self._start("recover"', 'key = self._api_key(record.get("region", "ov"))\n            self._start("recover"')
        text = text.replace('            parent = self.current()\n            operation_id', '            parent = self.current()\n            key = self._api_key(parent.get("region", "ov"))\n            operation_id')
    else:
        text = text.replace('填写 Tripo API Key（仅本次内存）', '在全局账号设置中配置 Tripo API Key')
        text = text.replace('使用 Tripo API Key，按 API 账户额度计费。', '使用全局账号设置中的区域与 API Key，按 API 账户额度计费。')
    path.write_text(text, encoding='utf-8')
path = root / 'ui/panel.py'
text = path.read_text(encoding='utf-8-sig').replace('from .style import STYLE', 'from .style import STYLE\nfrom .account import AccountDialog\nfrom ..account import REGIONS')
text = text.replace('        layout.addLayout(header)\n        self.tabs', '''        layout.addLayout(header)
        account_row = QtWidgets.QHBoxLayout()
        self.account_status = QtWidgets.QLabel()
        account_row.addWidget(self.account_status)
        account_row.addStretch()
        account_button = QtWidgets.QPushButton("账号设置…")
        account_button.clicked.connect(self._account_settings)
        account_row.addWidget(account_button)
        layout.addLayout(account_row)
        self._account_status()
        self.tabs''')
text = text.replace('    def _switch(self, index):', '''    def _account_status(self):
        settings = self.service.accounts
        self.account_status.setText(REGIONS[settings.region]["label"] + " · " + ("Key 已保存" if settings.configured() else "未设置 Key"))

    def _account_settings(self):
        dialog = AccountDialog(self.service.accounts, self)
        dialog.exec_() if hasattr(dialog, "exec_") else dialog.exec()
        self._account_status()
        dialog.deleteLater()

    def _switch(self, index):''')
text = text.replace('        self.service.session_api_key = ""', '        self.service.accounts.close()')
path.write_text(text, encoding='utf-8')
