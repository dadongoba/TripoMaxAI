"""M3b 文生模型链路的离线单测（无 Max、无网络、**不提交任何生成任务**）。

这些测试守的是计费边界，而不是 happy path：

1. 参数错必须在 dispatch 阶段就挡住（晚几秒报错，用户会以为任务已提交）。
2. ``submission_unknown`` 不许变成「重试」——那是第二次付费生成。
3. 导出必须走 ``text.*``，不能误用 ``asset.export``（那是另一条链路、另一份记录）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tripo_max_ai.ui.web import model_gen  # noqa: E402
from tripo_max_ai.ui.web.commands import CommandRouter  # noqa: E402
from tripo_max_ai.ui.web.protocol import ERROR_CODES, RETRYABLE_CODES  # noqa: E402

LOCAL_JOB = "b" * 32
PROJECT = "p" * 32


class FakeBridge:
    def __init__(self, script):
        self.calls = []
        self._script = script
        self.last_region = "cn"

    def call(self, action, payload=None, timeout=None):
        self.calls.append((action, dict(payload or {})))
        return self._script(action, payload or {}, len(self.calls))

    def actions(self):
        return [name for name, _ in self.calls]


class FakeService:
    def __init__(self, bridge):
        self._bridge = bridge

    def channel(self):
        return self._bridge


def _job(stage, **extra):
    payload = {
        "id": LOCAL_JOB,
        "kind": "model",
        "stage": stage,
        "project_id": PROJECT,
        "prompt": "一把木椅",
        "model_version": "v3.1-20260211",
        "operations": [],
    }
    payload.update(extra)
    return {"ok": True, "data": {"job": payload}}


class SubmitTests(unittest.TestCase):
    def test_maps_camel_case_to_studio_body(self):
        bridge = FakeBridge(lambda a, p, n: _job("queued"))
        result = model_gen.submit(
            bridge,
            {
                "prompt": "一把木椅",
                "model_version": "v3.1-20260211",
                "face_limit": 30000,
                "texture": True,
                "quad": True,
                "geometry_quality": "detailed",
            },
        )
        action, body = bridge.calls[0]
        self.assertEqual(action, "text.submit")
        self.assertEqual(body["face_limit"], 30000)
        self.assertTrue(body["quad"])
        self.assertEqual(body["geometry_quality"], "detailed")
        self.assertEqual(result["localJobId"], LOCAL_JOB)
        self.assertEqual(result["stage"], "queued")

    def test_submission_unknown_is_never_retryable(self):
        job = {"id": LOCAL_JOB, "stage": "submission_unknown", "operations": []}
        bridge = FakeBridge(lambda a, p, n: {"ok": False, "error": "submission_unknown",
                                             "data": {"job": job}})
        with self.assertRaises(model_gen.GenerateError) as ctx:
            model_gen.submit(bridge, {"prompt": "x"})
        self.assertEqual(ctx.exception.code, "E_GENERATE_UNKNOWN")
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(ctx.exception.local_job, job)
        self.assertEqual(bridge.actions(), ["text.submit"], "提交失败绝不能自动重发")

    def test_invalid_command_maps_to_bad_payload(self):
        bridge = FakeBridge(lambda a, p, n: {"ok": False, "error": "invalid_command",
                                             "message": "模型描述需要 1–1024 字符"})
        with self.assertRaises(model_gen.GenerateError) as ctx:
            model_gen.submit(bridge, {"prompt": "x"})
        self.assertEqual(ctx.exception.code, "E_BAD_PAYLOAD")
        self.assertIn("1024", str(ctx.exception))
        self.assertFalse(ctx.exception.retryable)

    def test_quota_maps_to_dedicated_code(self):
        bridge = FakeBridge(lambda a, p, n: {"ok": False, "error": "quota_exceeded"})
        with self.assertRaises(model_gen.GenerateError) as ctx:
            model_gen.submit(bridge, {"prompt": "x"})
        self.assertEqual(ctx.exception.code, "E_QUOTA")

    def test_transport_failure_is_retryable(self):
        # 传输层不可用发生在提交之前：没有任务被创建，重试是安全的。
        def boom(action, payload, n):
            raise RuntimeError("worker 启动失败")

        with self.assertRaises(model_gen.GenerateError) as ctx:
            model_gen.submit(FakeBridge(boom), {"prompt": "x"})
        self.assertEqual(ctx.exception.code, "E_STUDIO_UNAVAILABLE")
        self.assertTrue(ctx.exception.retryable)


class StatusTests(unittest.TestCase):
    def test_progress_is_normalized(self):
        bridge = FakeBridge(
            lambda a, p, n: _job("running", operations=[{"status": "running", "progress": 42}])
        )
        data = model_gen.status(bridge, LOCAL_JOB)
        self.assertEqual(bridge.calls[0], ("text.query", {"job_id": LOCAL_JOB}))
        self.assertEqual(data["percent"], 42)
        self.assertEqual(data["statuses"], ["running"])
        self.assertEqual(data["prompt"], "一把木椅")

    def test_progress_out_of_range_is_clamped(self):
        bridge = FakeBridge(lambda a, p, n: _job("running", operations=[{"progress": 250}]))
        self.assertEqual(model_gen.status(bridge, LOCAL_JOB)["percent"], 100)

    def test_terminal_failed_stage_is_passed_through(self):
        bridge = FakeBridge(lambda a, p, n: _job("failed", error_code="render_error"))
        data = model_gen.status(bridge, LOCAL_JOB)
        self.assertEqual(data["stage"], "failed")
        self.assertTrue(model_gen.is_failed(data["stage"]))


class ListTests(unittest.TestCase):
    def test_jobs_carry_prompt_and_kind(self):
        reply = {
            "ok": True,
            "data": {
                "jobs": [
                    {"id": LOCAL_JOB, "kind": "model", "stage": "success", "prompt": "木椅"},
                    {"id": "c" * 32, "kind": "export", "stage": "running", "prompt": None},
                ]
            },
        }
        bridge = FakeBridge(lambda a, p, n: reply)
        jobs = model_gen.list_jobs(bridge)
        self.assertEqual(bridge.actions(), ["text.jobs"])
        self.assertEqual(jobs[0]["prompt"], "木椅")
        self.assertEqual(jobs[1]["kind"], "export")

    def test_list_error_maps_to_unavailable(self):
        bridge = FakeBridge(lambda a, p, n: {"ok": False, "error": "session_unavailable"})
        with self.assertRaises(model_gen.GenerateError) as ctx:
            model_gen.list_jobs(bridge)
        self.assertEqual(ctx.exception.code, "E_STUDIO_UNAVAILABLE")


class ExportTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.local = Path(self.tmp.name) / "result.zip"
        self.local.write_bytes(b"PK\x03\x04" + b"0" * 64)

    def test_export_uses_text_actions_only(self):
        polls = {"n": 0}

        def script(action, payload, n):
            if action == "text.export":
                return _job("queued", kind="export", source_job=LOCAL_JOB)
            if action == "text.query":
                polls["n"] += 1
                if polls["n"] == 1:
                    return _job("running", kind="export", operations=[{"progress": 30}])
                return _job("success", kind="export")
            if action == "text.download":
                return _job("success", kind="export", local_file=str(self.local))
            raise AssertionError("unexpected action " + action)

        bridge = FakeBridge(script)
        result = model_gen.export_model(bridge, LOCAL_JOB, poll=0.01, timeout=5)
        self.assertEqual(result["studioJobId"], LOCAL_JOB)
        self.assertEqual(result["suffix"], ".zip")
        self.assertEqual(
            bridge.actions(),
            ["text.export", "text.query", "text.query", "text.download"],
            "生成链路的导出必须走 text.*，误用 asset.export 会建第二条导出记录",
        )

    def test_export_submission_unknown_is_not_retryable(self):
        bridge = FakeBridge(
            lambda a, p, n: {"ok": False, "error": "submission_unknown",
                             "data": {"job": {"id": LOCAL_JOB, "stage": "submission_unknown"}}}
        )
        with self.assertRaises(model_gen.GenerateError) as ctx:
            model_gen.export_model(bridge, LOCAL_JOB, poll=0.01, timeout=1)
        self.assertEqual(ctx.exception.code, "E_EXPORT_UNKNOWN")
        self.assertFalse(ctx.exception.retryable)

    def test_export_timeout_keeps_job_for_resume(self):
        def script(action, payload, n):
            if action == "text.export":
                return _job("queued", kind="export")
            return _job("running", kind="export")

        bridge = FakeBridge(script)
        with self.assertRaises(model_gen.GenerateError) as ctx:
            model_gen.export_model(bridge, LOCAL_JOB, poll=0.01, timeout=0.1)
        self.assertEqual(ctx.exception.code, "E_TIMEOUT")
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(bridge.actions().count("text.export"), 1, "超时不许重新提交")


class RouterContractTests(unittest.TestCase):
    def _router(self, bridge=None):
        events = []
        router = CommandRouter(
            service=FakeService(bridge or FakeBridge(lambda a, p, n: _job("queued"))),
            emit=lambda name, payload: events.append((name, payload)),
            runner=lambda task: task(),  # 同步执行，便于断言事件
        )
        return router, events

    def test_generation_actions_are_paid(self):
        router, _ = self._router()
        caps = router.dispatch("app.capabilities", {})["data"]
        self.assertIn("model.generate", caps["features"]["paidActions"])
        self.assertIn("model.export", caps["features"]["paidActions"])
        self.assertEqual(
            caps["features"]["generation"]["submitAction"], "model.generate"
        )
        self.assertTrue(caps["features"]["generation"]["durableJobs"])

    def test_empty_prompt_rejected_before_submit(self):
        bridge = FakeBridge(lambda a, p, n: _job("queued"))
        router, _ = self._router(bridge)
        reply = router.dispatch("model.generate", {"prompt": "   "})
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "E_BAD_PAYLOAD")
        self.assertEqual(bridge.actions(), [], "参数错不能先提交再报错")

    def test_unknown_field_rejected(self):
        router, _ = self._router()
        reply = router.dispatch("model.generate", {"prompt": "椅子", "force": True})
        self.assertEqual(reply["error"]["code"], "E_BAD_PAYLOAD")

    def test_p1_quad_rejected_early(self):
        router, _ = self._router()
        reply = router.dispatch(
            "model.generate",
            {"prompt": "椅子", "modelVersion": "Nexus-v1.0-20260214", "quad": True},
        )
        self.assertEqual(reply["error"]["code"], "E_BAD_PAYLOAD")

    def test_face_limit_must_be_int(self):
        router, _ = self._router()
        reply = router.dispatch("model.generate", {"prompt": "椅子", "faceLimit": "30000"})
        self.assertEqual(reply["error"]["code"], "E_BAD_PAYLOAD")

    def test_local_job_id_must_be_hex32(self):
        router, _ = self._router()
        for bad in ("", "../etc/passwd", "z" * 32):
            reply = router.dispatch("model.status", {"localJobId": bad})
            self.assertEqual(reply["error"]["code"], "E_BAD_PAYLOAD", bad)

    def test_generate_failure_surfaces_as_job_error(self):
        job = {"id": LOCAL_JOB, "stage": "submission_unknown", "operations": []}
        bridge = FakeBridge(
            lambda a, p, n: {"ok": False, "error": "submission_unknown", "data": {"job": job}}
        )
        router, events = self._router(bridge)
        router.dispatch("model.generate", {"prompt": "椅子"})
        errors = [payload for name, payload in events if name == "job.error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["error"]["code"], "E_GENERATE_UNKNOWN")
        self.assertFalse(errors[0]["error"]["retryable"])
        self.assertEqual(errors[0]["error"]["detail"]["localJobId"], LOCAL_JOB)

    def test_status_returns_summary_via_job_channel(self):
        bridge = FakeBridge(
            lambda a, p, n: _job("running", operations=[{"status": "running", "progress": 66}])
        )
        router, events = self._router(bridge)
        reply = router.dispatch("model.status", {"localJobId": LOCAL_JOB})
        self.assertTrue(reply.get("jobId"))
        results = [payload for name, payload in events if name == "job.result"]
        self.assertEqual(results[0]["data"]["percent"], 66)

    def test_new_codes_registered_and_not_retryable(self):
        for code in ("E_GENERATE_FAILED", "E_GENERATE_UNKNOWN"):
            self.assertIn(code, ERROR_CODES)
            self.assertNotIn(code, RETRYABLE_CODES, "生成失败重试 = 第二次付费")


if __name__ == "__main__":
    unittest.main()
