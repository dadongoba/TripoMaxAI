"""数据层通路（外部解释器 + 区域探测）的离线单测。

覆盖 M2 真机事故的三个成因，防止回退：
1. 区域不能信 QSettings（两份键会漂移）→ 必须按 CDP 实际页面判定；
2. Studio 命令必须交给外部解释器（Max 内没有 websocket-client）；
3. worker 的 session_unavailable 必须把原始 message 透给前端。
"""
from __future__ import annotations

import json
import os
import unittest
from typing import Any, Dict, List, Optional

from tripo_max_ai.ui.web import studio_link
from tripo_max_ai.ui.web.commands import _map_reply_error
from tripo_max_ai.ui.web.protocol import CommandError
from tripo_max_ai.studio_browser_transport import StudioBrowserTransport, StudioUnavailable


class DetectRegionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original = studio_link._get_json

    def tearDown(self) -> None:
        studio_link._get_json = self._original

    def _stub(self, targets: List[Dict[str, Any]]) -> None:
        studio_link._get_json = lambda port, path, timeout=3.0: targets

    def test_detects_cn_page(self) -> None:
        self._stub([{"type": "page", "url": "https://studio.tripo3d.com/workspace"}])
        self.assertEqual(studio_link.detect_region(9223), "cn")

    def test_detects_ov_page(self) -> None:
        self._stub([{"type": "page", "url": "https://studio.tripo3d.ai/workspace"}])
        self.assertEqual(studio_link.detect_region(9223), "ov")

    def test_ignores_non_page_targets(self) -> None:
        self._stub(
            [
                {"type": "service_worker", "url": "https://studio.tripo3d.com/sw.js"},
                {"type": "page", "url": "https://example.com/"},
            ]
        )
        self.assertIsNone(studio_link.detect_region(9223))

    def test_returns_none_when_cdp_unreachable(self) -> None:
        def boom(port, path, timeout=3.0):
            raise OSError("connection refused")

        studio_link._get_json = boom
        self.assertIsNone(studio_link.detect_region(9223))

    def test_picks_dominant_region(self) -> None:
        self._stub(
            [
                {"type": "page", "url": "https://studio.tripo3d.com/a"},
                {"type": "page", "url": "https://studio.tripo3d.ai/b"},
                {"type": "page", "url": "https://studio.tripo3d.ai/c"},
            ]
        )
        self.assertEqual(studio_link.detect_region(9223), "ov")


class EnsureActiveTests(unittest.TestCase):
    """后台标签页冻结的检测与解冻（真机实测：冻结时同步 eval 仍返回，异步全挂）。"""

    class _FakeWs:
        def __init__(self, replies):
            self.sent = []
            self.timeouts = []
            self._replies = list(replies)

        def send(self, data):
            self.sent.append(json.loads(data))

        def recv(self):
            if not self._replies:
                raise RuntimeError("Connection timed out")
            item = self._replies.pop(0)
            if isinstance(item, BaseException):
                raise item
            return json.dumps(item)

        def settimeout(self, value):
            self.timeouts.append(value)

    def test_unfreezes_before_probing(self):
        ws = self._FakeWs([{"id": 0, "result": {}}, {"id": -1, "result": {"result": {"value": True}}}])
        self.assertTrue(StudioBrowserTransport._ensure_active(ws))
        self.assertEqual(ws.sent[0]["method"], "Page.setWebLifecycleState")
        self.assertEqual(ws.sent[0]["params"], {"state": "active"})
        self.assertEqual(ws.sent[1]["method"], "Runtime.evaluate")
        self.assertIn("setTimeout", ws.sent[1]["params"]["expression"])

    def test_still_frozen_fails_fast_with_clear_reason(self):
        ws = self._FakeWs([{"id": 0, "result": {}}])
        with self.assertRaises(StudioUnavailable) as ctx:
            StudioBrowserTransport._ensure_active(ws)
        self.assertIn("冻结", str(ctx.exception))


class WorkerBridgeTests(unittest.TestCase):
    def _bridge(self, captured: Dict[str, Any], stdout: str, stderr: str = "",
                code: int = 0, region: str = "cn") -> studio_link.WorkerBridge:
        def runner(cmd, text, env, timeout):
            captured["cmd"] = cmd
            captured["text"] = text
            captured["env"] = env
            return code, stdout, stderr

        return studio_link.WorkerBridge(
            port=9223, region=region, python="C:/fake/python.exe", runner=runner
        )

    def test_command_shape(self) -> None:
        captured: Dict[str, Any] = {}
        stdout = json.dumps({"id": 1, "ok": True, "data": {"projects": []}})
        bridge = self._bridge(captured, stdout)
        bridge.call("assets.list", {"offset": 0, "size": 12})
        cmd = captured["cmd"]
        self.assertEqual(cmd[0], "C:/fake/python.exe")
        self.assertIn("--oneshot", cmd)
        self.assertEqual(cmd[cmd.index("--port") + 1], "9223")
        self.assertNotIn("3dsmax.exe", " ".join(cmd))
        self.assertIn("studio_worker.py", " ".join(cmd))
        sent = json.loads(captured["text"])
        self.assertEqual(sent["action"], "assets.list")
        self.assertEqual(sent["region"], "cn")
        self.assertEqual(sent["payload"], {"offset": 0, "size": 12})

    def test_vendored_websocket_is_on_pythonpath(self) -> None:
        # 原版 Bridge 的教训：不能假设目标机器装过依赖。外部解释器可能连
        # websocket-client 都没有，所以它必须随插件走（vendor/）。
        captured: Dict[str, Any] = {}
        bridge = self._bridge(captured, json.dumps({"id": 1, "ok": True, "data": {}}))
        bridge.call("assets.list", {})
        parts = captured["env"]["PYTHONPATH"].split(os.pathsep)
        self.assertTrue(studio_link.VENDOR_ROOT.is_dir(), "vendor 依赖目录必须随插件存在")
        self.assertIn(str(studio_link.VENDOR_ROOT), parts)
        self.assertTrue(
            (studio_link.VENDOR_ROOT / "websocket" / "__init__.py").is_file(),
            "vendor/websocket 必须真的存在，否则到了用户机器上整条链路不可用",
        )

    def test_pythonpath_points_at_src(self) -> None:
        captured: Dict[str, Any] = {}
        stdout = json.dumps({"id": 1, "ok": True, "data": {}})
        bridge = self._bridge(captured, stdout)
        bridge.call("assets.list", {})
        self.assertIn("src", captured["env"]["PYTHONPATH"])

    def test_parses_last_json_line(self) -> None:
        captured: Dict[str, Any] = {}
        stdout = "\n".join(
            [
                json.dumps({"event": "ready"}),
                "some noisy warning",
                json.dumps({"id": 1, "ok": True, "data": {"projects": [], "total": 0}}),
            ]
        )
        bridge = self._bridge(captured, stdout)
        reply = bridge.call("assets.list", {})
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["data"]["total"], 0)

    def test_missing_output_reports_stderr(self) -> None:
        captured: Dict[str, Any] = {}
        bridge = self._bridge(captured, "", "Traceback: No module named 'websocket'", code=1)
        with self.assertRaises(studio_link.StudioLinkError) as ctx:
            bridge.call("assets.list", {})
        self.assertIn("websocket", str(ctx.exception))

    def test_auto_region_probes_each_call(self) -> None:
        captured: Dict[str, Any] = {}
        stdout = json.dumps({"id": 1, "ok": True})
        original = studio_link.detect_region
        calls = {"n": 0}

        def fake_detect(port=9223, timeout=3.0):
            calls["n"] += 1
            return "ov"

        studio_link.detect_region = fake_detect
        try:
            bridge = self._bridge(captured, stdout, region="")
            bridge.call("assets.list", {})
            bridge.call("assets.list", {})
        finally:
            studio_link.detect_region = original
        # auto 模式必须每次重新判定：用户切站点后不该需要重启面板。
        self.assertEqual(calls["n"], 2)
        self.assertEqual(bridge.last_region, "ov")
        self.assertEqual(json.loads(captured["text"])["region"], "ov")

    def test_auto_region_without_page_fails_loudly(self) -> None:
        captured: Dict[str, Any] = {}
        original = studio_link.detect_region
        studio_link.detect_region = lambda port=9223, timeout=3.0: None
        try:
            bridge = self._bridge(captured, "{}", region="")
            with self.assertRaises(studio_link.StudioLinkError) as ctx:
                bridge.call("assets.list", {})
        finally:
            studio_link.detect_region = original
        self.assertIn("工作页", str(ctx.exception))
        self.assertNotIn("cmd", captured)  # 不该在没区域时白起进程

    def test_per_call_timeout_override(self) -> None:
        """下载可以放宽窗口，普通动作仍走 60s 快速失败——不能一刀切。"""
        captured: Dict[str, Any] = {}

        def runner(cmd, text, env, timeout):
            captured["timeout"] = timeout
            return 0, json.dumps({"id": 1, "ok": True, "data": {}}), ""

        bridge = studio_link.WorkerBridge(
            port=9223, region="cn", python="C:/fake/python.exe", runner=runner
        )
        bridge.call("assets.list", {})
        self.assertEqual(captured["timeout"], studio_link.DEFAULT_TIMEOUT)
        bridge.call("text.download", {"job_id": "x"}, timeout=300.0)
        self.assertEqual(captured["timeout"], 300.0)
        bridge.call("assets.list", {})
        self.assertEqual(captured["timeout"], studio_link.DEFAULT_TIMEOUT)

    def test_missing_interpreter_fails_without_spawn(self) -> None:
        captured: Dict[str, Any] = {}

        def runner(cmd, text, env, timeout):
            captured["cmd"] = cmd
            return 0, "{}", ""

        bridge = studio_link.WorkerBridge(port=9223, region="cn", python="", runner=runner)
        original = studio_link.resolve_external_python
        studio_link.resolve_external_python = lambda: ""
        try:
            with self.assertRaises(studio_link.StudioLinkError) as ctx:
                bridge.call("assets.list", {})
        finally:
            studio_link.resolve_external_python = original
        self.assertIn("解释器", str(ctx.exception))
        self.assertNotIn("cmd", captured)


class ReplyErrorMappingTests(unittest.TestCase):
    def test_session_unavailable_keeps_reason(self) -> None:
        err: CommandError = _map_reply_error(
            {"ok": False, "error": "session_unavailable",
             "message": "外部会话 Python 缺少 websocket-client"}
        )
        self.assertEqual(err.code, "E_STUDIO_UNAVAILABLE")
        self.assertIn("websocket", err.message)

    def test_unknown_code_falls_back(self) -> None:
        err = _map_reply_error({"ok": False, "error": "weird"})
        self.assertEqual(err.code, "E_STUDIO_UNAVAILABLE")
        self.assertIn("weird", err.message)


if __name__ == "__main__":
    unittest.main()
