from pathlib import Path
root = Path(r'E:\AIPJ\TripoMaxAI')
path = root / 'src/tripo_max_ai/ui/processing.py'
text = path.read_text(encoding='utf-8-sig').replace('''        operation = self.service.new_operation(self.feature)
''', '''        self.poll_timer.stop()
        operation = self.service.new_operation(self.feature)
''')
text = text.replace('''                self.active_op = record["operation_id"]
                self.select_operation(self.active_op)
''', '''                self.active_op = record["operation_id"]
                operation = self.service.store.get(self.active_op)
                self.target.setText("任务输入：" + "、".join(operation["body"]["target"].get("names", [])))
                self.select_operation(self.active_op)
''')
path.write_text(text, encoding='utf-8')
path = root / 'src/tripo_max_ai/processing_tasks.py'
text = path.read_text(encoding='utf-8-sig')
# Guard the conversion against a second task while a submitted child remains uncertain.
# Concrete pre-submit rejection is safe to correct; uncertain submissions retain reservations.
text = text.replace('''        return self._start(record, key, build)

    def fetch''', '''        try:
            return self._start(record, key, build)
        except SubmissionUnknown:
            raise
        except Exception:
            child = self.get(record["id"])
            if not child.get("task_id") and child["status"] == "failed":
                parent.pop("conversion", None)
                self._save(parent)
            raise

    def fetch''')
path.write_text(text, encoding='utf-8')
