"""M3a 导出/下载/导入的离线单测（无 Max、无网络、无真实导出）。

重点是把**不会自动暴露的失败分支**钉死，尤其是「失败后不许重复提交」——
那条一旦破坏就是重复计费，用户不会知道，测试也不会报错。
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tripo_max_ai.ui.web import asset_export, max_link  # noqa: E402
from tripo_max_ai.ui.web.commands import CommandRouter  # noqa: E402
from tripo_max_ai.ui.web.protocol import ERROR_CODES, EVENT_NAMES  # noqa: E402

JOB_ID = "a" * 32


class FakeBridge:
    """按调用顺序返回预置回复，并完整记录调用序列。"""

    def __init__(self, script):
        self.calls = []
        self.timeouts = []  # (action, timeout)：钉死下载必须拿到放宽的窗口
        self._script = script
        self.last_region = "cn"

    def call(self, action, payload=None, timeout=None):
        self.calls.append((action, dict(payload or {})))
        self.timeouts.append((action, timeout))
        return self._script(action, payload or {}, len(self.calls))

    def actions(self):
        return [name for name, _ in self.calls]


def _job(stage, **extra):
    payload = {"id": JOB_ID, "stage": stage, "project_id": "p" * 32, "operations": []}
    payload.update(extra)
    return {"ok": True, "data": {"job": payload}}


class ExportFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.local = Path(self.tmp.name) / "result.fbx"
        self.local.write_bytes(b"Kaydara FBX Binary  \x00" + b"0" * 64)

    def test_happy_path_submits_polls_and_downloads(self):
        polls = {"n": 0}

        def script(action, payload, n):
            if action == "asset.export":
                return _job("queued")
            if action == "asset.query":
                polls["n"] += 1
                if polls["n"] == 1:
                    return _job("running", operations=[{"progress": 40}])
                return _job("success")
            if action == "asset.download":
                return _job("success", local_file=str(self.local))
            raise AssertionError("unexpected action " + action)

        progress = []
        result = asset_export.export_and_download(
            FakeBridge(script), "p" * 32, on_progress=progress.append, poll=0.01, timeout=5
        )
        self.assertEqual(result["studioJobId"], JOB_ID)
        self.assertEqual(result["bytes"], self.local.stat().st_size)
        self.assertEqual(result["suffix"], ".fbx")
        phases = [p["phase"] for p in progress]
        self.assertIn("submitting", phases)
        self.assertIn("exporting", phases)
        self.assertIn("downloading", phases)
        self.assertIn("downloaded", phases)

    def test_download_gets_widened_timeout_window(self):
        """下载是唯一的长动作：子进程窗口必须盖住 worker 内部 90s×3 重试。

        真机踩过：默认 60s 先杀 oneshot，报「Studio 命令超时（60s）」，
        而轮询/提交都成功了——白白浪费一次已计费的导出。
        """

        def script(action, payload, n):
            if action == "asset.export":
                return _job("success")
            if action == "asset.download":
                return _job("success", local_file=str(self.local))
            raise AssertionError("unexpected action " + action)

        bridge = FakeBridge(script)
        asset_export.export_and_download(bridge, "p" * 32, poll=0.01, timeout=5)
        timeout_of = dict(bridge.timeouts)
        self.assertEqual(
            timeout_of["asset.download"],
            asset_export.DOWNLOAD_TIMEOUT_SEC,
            "下载调用必须使用放宽的下载超时，而不是默认 60s",
        )
        # 其他动作仍走默认窗口（None = 沿用实例超时），不要一刀切放宽。
        self.assertIsNone(timeout_of["asset.export"])

    def test_reused_export_is_flagged_to_frontend(self):
        """worker 秒传时前端要能显示「复用已有文件」，否则用户以为没做事。"""

        def script(action, payload, n):
            if action == "asset.download":
                return _job("success", local_file=str(self.local), reused=True)
            raise AssertionError("unexpected action " + action)

        progress = []
        result = asset_export.download_export(
            FakeBridge(script), {"id": JOB_ID, "stage": "success"}, on_progress=progress.append
        )
        self.assertTrue(result["reused"])
        self.assertIn("reused", [p["phase"] for p in progress])

    def test_submission_unknown_never_retries(self):
        """提交结果未知时只能报错，重发可能造成第二次计费。"""
        bridge = FakeBridge(lambda a, p, n: {
            "ok": False, "error": "submission_unknown",
            "data": {"job": {"id": JOB_ID, "stage": "submission_unknown"}},
        })
        with self.assertRaises(asset_export.ExportError) as ctx:
            asset_export.export_and_download(bridge, "p" * 32, poll=0.01)
        self.assertEqual(ctx.exception.code, "E_EXPORT_UNKNOWN")
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(bridge.actions(), ["asset.export"])

    def test_timeout_reports_job_and_does_not_resubmit(self):
        bridge = FakeBridge(lambda a, p, n: _job("running"))
        with self.assertRaises(asset_export.ExportError) as ctx:
            asset_export.export_and_download(bridge, "p" * 32, poll=0.01, timeout=0.15)
        self.assertEqual(ctx.exception.code, "E_TIMEOUT")
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.studio_job["id"], JOB_ID)
        # 只提交一次：超时后重新 export 就是第二条付费任务。
        self.assertEqual(bridge.actions().count("asset.export"), 1)

    def test_failed_stage_is_terminal(self):
        bridge = FakeBridge(lambda a, p, n: _job("failed", error_code="render_error"))
        with self.assertRaises(asset_export.ExportError) as ctx:
            asset_export.export_and_download(bridge, "p" * 32, poll=0.01)
        self.assertEqual(ctx.exception.code, "E_EXPORT_FAILED")
        self.assertIn("render_error", str(ctx.exception))

    def test_download_missing_file_fails(self):
        def script(action, payload, n):
            if action == "asset.export":
                return _job("success")
            if action == "asset.download":
                return _job("success", local_file=str(Path(self.tmp.name) / "nope.fbx"))
            return _job("success")

        with self.assertRaises(asset_export.ExportError) as ctx:
            asset_export.export_and_download(FakeBridge(script), "p" * 32, poll=0.01)
        self.assertEqual(ctx.exception.code, "E_EXPORT_FAILED")

    def test_resume_never_creates_export(self):
        bridge = FakeBridge(lambda a, p, n: (
            _job("success", local_file=str(self.local)) if a == "asset.download" else _job("success")
        ))
        result = asset_export.resume_export(bridge, JOB_ID, poll=0.01)
        self.assertEqual(result["studioJobId"], JOB_ID)
        self.assertNotIn("asset.export", bridge.actions())

    def test_quota_maps_to_dedicated_code(self):
        bridge = FakeBridge(lambda a, p, n: {"ok": False, "error": "quota_exceeded"})
        with self.assertRaises(asset_export.ExportError) as ctx:
            asset_export.export_and_download(bridge, "p" * 32, poll=0.01)
        self.assertEqual(ctx.exception.code, "E_QUOTA")

    def test_short_project_id_rejected_before_any_call(self):
        bridge = FakeBridge(lambda a, p, n: _job("queued"))
        with self.assertRaises(asset_export.ExportError) as ctx:
            asset_export.export_and_download(bridge, "abc", poll=0.01)
        self.assertEqual(ctx.exception.code, "E_BAD_PAYLOAD")
        self.assertEqual(bridge.actions(), [])

    def test_download_failure_after_success_is_resumable(self):
        # 真机故障：导出 success、下载阶段网络抖动。重新下载零费用（不触发任何
        # 提交），必须允许接回——上一版判成不可重试的 E_BAD_PAYLOAD 把用户挡死了。
        def script(action, payload, n):
            if action == "asset.export":
                return _job("success")
            return {"ok": False, "error": "invalid_command",
                    "message": "结果下载失败（URLError: timeout）；不会重新创建导出任务",
                    "data": {"job": {"id": JOB_ID, "stage": "success", "operations": []}}}

        bridge = FakeBridge(script)
        with self.assertRaises(asset_export.ExportError) as ctx:
            asset_export.export_and_download(bridge, "p" * 32, poll=0.01)
        self.assertEqual(ctx.exception.code, "E_EXPORT_FAILED")
        self.assertTrue(ctx.exception.retryable, "下载失败必须可重试/可接回")
        self.assertEqual(
            ctx.exception.studio_job, {"id": JOB_ID, "stage": "success", "operations": []}
        )

    def test_payload_error_without_success_is_not_retryable(self):
        # 参数类错误（非下载阶段）仍然不许重试按钮。
        def script(action, payload, n):
            return {"ok": False, "error": "invalid_command", "message": "需要项目 ID",
                    "data": {"job": {"id": JOB_ID, "stage": "queued", "operations": []}}}

        bridge = FakeBridge(script)
        with self.assertRaises(asset_export.ExportError) as ctx:
            asset_export.export_and_download(bridge, "p" * 32, poll=0.01)
        self.assertEqual(ctx.exception.code, "E_BAD_PAYLOAD")
        self.assertFalse(ctx.exception.retryable)


class ImportGuardTests(unittest.TestCase):
    def test_rejects_path_outside_allowed_roots(self):
        outside = Path(tempfile.gettempdir()) / "definitely-not-exported" / "x.fbx"
        with self.assertRaises(max_link.MaxImportError) as ctx:
            max_link.import_model(str(outside))
        self.assertEqual(ctx.exception.code, "E_BAD_PAYLOAD")

    def test_rejects_empty_path(self):
        with self.assertRaises(max_link.MaxImportError):
            max_link.import_model("")

    def test_zip_with_unsupported_entry_rejected(self):
        import zipfile

        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "pkg.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("payload.exe", b"MZ")
            with self.assertRaises(max_link.MaxImportError) as ctx:
                max_link.unpack_if_zip(archive)
            self.assertEqual(ctx.exception.code, "E_BAD_PAYLOAD")

    def test_zip_slip_rejected(self):
        import zipfile

        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "pkg.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("../escape.fbx", b"x")
            with self.assertRaises(max_link.MaxImportError):
                max_link.unpack_if_zip(archive)

    def test_zip_picks_fbx_over_obj(self):
        import zipfile

        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "pkg.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("model.obj", b"v 0 0 0\n")
                zf.writestr("model.fbx", b"Kaydara FBX Binary  \x00")
            picked = max_link.unpack_if_zip(archive)
            self.assertEqual(picked.suffix.lower(), ".fbx")

    def test_non_ascii_dir_unpacks_into_ascii_staging(self):
        # 原版 Bridge 的教训：Max 的 FBX 导入器在非 ASCII 路径下解不出内嵌贴图，
        # 结果是「导入成功但全白」且不报错。所以导出包在中文目录时必须改解到
        # ASCII 暂存根，而不是原样展开。
        import zipfile

        with tempfile.TemporaryDirectory() as tmp:
            chinese = Path(tmp) / "中文目录"
            chinese.mkdir()
            archive = chinese / "job.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("model.fbx", b"Kaydara FBX Binary  \x00")
                zf.writestr("model.fbm/Color.jpg", b"\xff\xd8")
            staging = Path(tmp) / "staging"
            old = os.environ.get("TRIPOMAXAI_IMPORT_STAGING")
            os.environ["TRIPOMAXAI_IMPORT_STAGING"] = str(staging)
            try:
                picked = max_link.unpack_if_zip(archive)
            finally:
                if old is None:
                    os.environ.pop("TRIPOMAXAI_IMPORT_STAGING", None)
                else:
                    os.environ["TRIPOMAXAI_IMPORT_STAGING"] = old
            self.assertTrue(str(picked).isascii(), "解包结果必须落在 ASCII 路径：%s" % picked)
            self.assertTrue(picked.is_file())
            self.assertTrue((picked.parent / "model.fbm" / "Color.jpg").is_file(),
                            "贴图子目录必须一起搬到暂存根，否则还是白模")

    def test_non_ascii_staging_root_is_rejected(self):
        # 连暂存根都是中文（纯中文 Windows 用户名）时不能硬着头皮导入：那一定白模。
        with tempfile.TemporaryDirectory() as tmp:
            chinese = Path(tmp) / "中文目录"
            chinese.mkdir()
            staging = chinese / "staging"
            old = os.environ.get("TRIPOMAXAI_IMPORT_STAGING")
            os.environ["TRIPOMAXAI_IMPORT_STAGING"] = str(staging)
            try:
                with self.assertRaises(max_link.MaxImportError) as ctx:
                    max_link.unpack_if_zip(chinese / "job.zip")
            finally:
                if old is None:
                    os.environ.pop("TRIPOMAXAI_IMPORT_STAGING", None)
                else:
                    os.environ["TRIPOMAXAI_IMPORT_STAGING"] = old
            self.assertEqual(ctx.exception.code, "E_BAD_PAYLOAD")
            self.assertIn("ASCII", str(ctx.exception))


class RouterContractTests(unittest.TestCase):
    def test_paid_actions_exposed(self):
        router = CommandRouter()
        caps = router.dispatch("app.capabilities", {})["data"]
        self.assertIn("asset.export", caps["features"]["paidActions"])
        self.assertIn("asset.export", caps["mutating"])
        self.assertIn("asset.import", caps["actions"])

    def test_export_requires_project_id(self):
        router = CommandRouter()
        reply = router.dispatch("asset.export", {})
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "E_BAD_PAYLOAD")

    def test_export_rejects_unknown_field(self):
        router = CommandRouter()
        reply = router.dispatch("asset.export", {"projectId": "p" * 32, "force": True})
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "E_BAD_PAYLOAD")

    def test_import_rejects_animation_non_bool(self):
        router = CommandRouter()
        reply = router.dispatch("asset.import", {"path": "x.fbx", "animation": "yes"})
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "E_BAD_PAYLOAD")

    def test_new_codes_registered(self):
        for code in ("E_EXPORT_FAILED", "E_EXPORT_UNKNOWN", "E_IMPORT_FAILED", "E_QUOTA"):
            self.assertIn(code, ERROR_CODES)
        self.assertIn("job.progress", EVENT_NAMES)


class WorkerWiringTests(unittest.TestCase):
    def test_oneshot_command_carries_data_root(self):
        """oneshot 不带 data-root 就拿不到 workflow，asset.* 会全判不可用。"""
        from tripo_max_ai.ui.web.studio_link import WorkerBridge

        seen = {}

        def runner(cmd, text, env, timeout):
            seen["cmd"] = cmd
            return 0, '{"ok":true,"data":{}}', ""

        bridge = WorkerBridge(port=9223, region="cn", python=sys.executable,
                              runner=runner, data_root=Path(tempfile.gettempdir()))
        bridge.call("assets.list", {"offset": 0, "size": 1})
        self.assertIn("--oneshot", seen["cmd"])
        self.assertIn("--data-root", seen["cmd"])
        self.assertEqual(seen["cmd"][seen["cmd"].index("--data-root") + 1],
                         str(Path(tempfile.gettempdir())))

    def test_progress_callback_swallows_errors(self):
        """进度回调抛异常不能中断导出（面板关掉时就是这种情形）。"""
        def boom(_payload):
            raise RuntimeError("panel gone")

        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "r.fbx"
            local.write_bytes(b"x")

            def script(action, payload, n):
                if action == "asset.download":
                    return _job("success", local_file=str(local))
                return _job("success")

            result = asset_export.export_and_download(
                FakeBridge(script), "p" * 32, on_progress=boom, poll=0.01
            )
            self.assertEqual(result["studioJobId"], JOB_ID)


class ThreadGuardTests(unittest.TestCase):
    def test_import_refuses_off_main_thread(self):
        """在后台线程调 asset.import 必须被拒，不能去碰 pymxs。"""
        router = CommandRouter()
        reply = {}

        def worker():
            reply.update(router.dispatch("asset.import", {"path": "x.fbx"}))

        thread = threading.Thread(target=worker, name="NotMain")
        thread.start()
        thread.join(5)
        self.assertFalse(reply.get("ok"))
        # dispatch 本身在主线程外也会被 job 序号更新，但 asset.import 是同步动作，
        # 这里必须给出明确拒绝而不是尝试导入。
        self.assertEqual(reply["error"]["code"], "E_INTERNAL")


if __name__ == "__main__":
    unittest.main()
