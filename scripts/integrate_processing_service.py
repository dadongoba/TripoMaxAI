from pathlib import Path
root = Path(r'E:\AIPJ\TripoMaxAI/src/tripo_max_ai')
path = root / 'domain.py'
text = path.read_text(encoding='utf-8-sig')
a = text.index('TRANSITIONS = {')
b = text.index('\n\n\ndef canonical', a)
text = text[:a] + '''TRANSITIONS = {
    "draft": {"preparing", "submitting", "candidate_ready", "failed"},
    "preparing": {"input_ready", "failed"},
    "input_ready": {"submitting", "candidate_ready", "failed"},
    "submitting": {"queued", "failed", "submission_unknown"},
    "queued": {"processing", "input_ready", "submitting", "candidate_ready", "failed", "stopped_waiting"},
    "processing": {"queued", "input_ready", "submitting", "candidate_ready", "failed", "stopped_waiting"},
    "stopped_waiting": {"queued", "processing", "input_ready", "submitting", "candidate_ready", "failed"},
    "failed": {"preparing", "submitting", "queued", "candidate_ready"},
    "submission_unknown": {"queued", "failed"},
    "candidate_ready": {"submitting"},
}''' + text[b:]
text = text.replace('Feature.TEXTURE: set(),', 'Feature.TEXTURE: {"add_textured_branch"},')
path.write_text(text, encoding='utf-8')
path = root / 'service.py'
text = path.read_text(encoding='utf-8-sig')
text = text.replace('{"draft", "input_ready", "failed", "candidate_ready"}', '{"draft", "input_ready", "queued", "processing", "failed", "candidate_ready"}')
text = text.replace('        if operation["feature"] == "texture":\n            raise WorkflowError("智绘需要材质通道映射；本批不将模型导入冒充贴图应用")\n', '')
text = text.replace('Feature.UV: "add_model_branch", Feature.MOTION', 'Feature.UV: "add_model_branch", Feature.TEXTURE: "add_textured_branch", Feature.MOTION')
text += '''
    def apply_channels(self, candidate_id, source_handles, mode, transfer_uv=False):
        if mode not in {"uv", "material"}:
            raise WorkflowError("无效应用类型")
        candidate = self.store.candidate(candidate_id)
        operation = self.store.get(candidate["operation_id"])
        expected = "uv" if mode == "uv" else "texture"
        if operation["feature"] != expected:
            raise WorkflowError("候选与应用类型不一致")
        self.artifacts.verify(candidate["body"]["artifact"]["fingerprint"])
        target = Target.from_dict(operation["body"]["target"])
        report = self.application_report(candidate_id)
        if not report.allowed:
            raise WorkflowError(report.reason)
        key = digest({"candidate": candidate_id, "source": list(source_handles), "mode": mode,
                      "transfer_uv": bool(transfer_uv), "target": target.to_dict()})
        transaction, fresh = self.store.reserve_application(candidate_id, key, {"action": mode})
        if not fresh:
            if transaction["state"] == "applied":
                return json.loads(transaction["body"])
            raise WorkflowError("此应用事务已存在，请先核对场景；不能重复执行")
        try:
            result = self.host.apply_result_channels(target, source_handles, mode, transfer_uv)
        except Exception as exc:
            self.store.finish_application(transaction["id"], "failed", {"error": str(exc)[:500]})
            raise
        self.store.finish_application(transaction["id"], "applied", result)
        return result
'''
path.write_text(text, encoding='utf-8')
