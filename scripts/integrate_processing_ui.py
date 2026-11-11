from pathlib import Path
root = Path(r'E:\AIPJ\TripoMaxAI/src/tripo_max_ai')
path = root / 'ui/creation.py'
text = path.read_text(encoding='utf-8-sig')
text = text.replace('        self.key.setEchoMode(QtWidgets.QLineEdit.Password)', '        self.key.setEchoMode(QtWidgets.QLineEdit.Password)\n        self.key.textChanged.connect(lambda value: setattr(self.service, "session_api_key", value.strip()))')
text = text.replace('key = self.key.text().strip()', 'key = self.key.text().strip() or getattr(self.service, "session_api_key", "")')
path.write_text(text, encoding='utf-8')
path = root / 'ui/processing.py'
text = path.read_text(encoding='utf-8-sig')
text = text.replace('self.task_list.currentIndexChanged.connect(self._select_task)', 'self.task_list.currentIndexChanged.connect(self._choose_task)')
text = text.replace('    def _select_task(self, *_):', '''    def _choose_task(self, *_):
        if self.task_list.currentData():
            record = self.current()
            self.active_op = record["operation_id"]
            operation = self.service.store.get(self.active_op)
            self.target.setText("任务输入：" + "、".join(operation["body"]["target"].get("names", [])))
        self._select_task()

    def _select_task(self, *_):''')
path.write_text(text, encoding='utf-8')
path = root / 'service.py'
text = path.read_text(encoding='utf-8-sig').replace('        self.host = host', '        self.host = host\n        self.session_api_key = ""')
path.write_text(text, encoding='utf-8')
path = root / 'host.py'
text = path.read_text(encoding='utf-8-sig').replace('                    self.rt.showTextureMap(node.material, True)', '                    try:\n                        self.rt.showTextureMap(node.material, True)\n                    except RuntimeError:\n                        pass')
path.write_text(text, encoding='utf-8')
