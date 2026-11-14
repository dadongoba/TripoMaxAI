"""提示词增强（官方免费 GET）与资产归属筛选的离线单测。

不碰 3ds Max / Qt / CDP，也不发起任何真实请求。
真机证据：官方 /v2/studio/task/prompt/crazy 当前返回 400 / code=2005
「提示词生成失败」，所以这里的重点是「失败映射清楚 + 前端原文不被覆盖」。
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai import studio_browser_transport as transport  # noqa: E402
from tripo_max_ai import studio_channel  # noqa: E402
from tripo_max_ai.ui.web.commands import CommandRouter  # noqa: E402
from tripo_max_ai.ui.web.protocol import CommandError  # noqa: E402


def sync_runner(task):
    task()


class FakeChannel:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def call(self, action, payload=None, timeout=None):
        self.calls.append((action, dict(payload or {}), timeout))
        return self.reply


class FakeService:
    def __init__(self, channel):
        self._channel = channel
        self.asset_calls = []

    def channel(self):
        return self._channel

    def list_assets(self, offset, size, asset_type, asset_filter):
        self.asset_calls.append(
            {"offset": offset, "size": size, "assetType": asset_type, "assetFilter": asset_filter}
        )
        return {
            "items": [], "offset": offset, "size": size, "total": 0,
            "hasMore": False, "readOnly": True,
        }


def make_router(reply):
    channel = FakeChannel(reply)
    service = FakeService(channel)
    events = []
    router = CommandRouter(
        service=service,
        emit=lambda name, payload: events.append((name, payload)),
        runner=sync_runner,
    )
    return router, channel, service, events


def job_result(events, name):
    found = [payload for event_name, payload in events if event_name == name]
    return found[-1] if found else None


class TransportContractTests(unittest.TestCase):
    def test_enhance_is_a_whitelisted_read_action(self):
        self.assertIn("prompt.enhance", transport.READ_ACTIONS)
        self.assertIn("prompt.enhance", studio_channel.ACTIONS)
        self.assertNotIn("prompt.enhance", studio_channel.MUTATIONS)

    def test_dispatch_js_uses_official_free_get(self):
        self.assertIn("'prompt.enhance'", transport.DISPATCH_JS)
        self.assertIn("/v2/studio/task/prompt/crazy", transport.DISPATCH_JS)
        self.assertIn("query:{prompt:p.prompt}", transport.DISPATCH_JS)

    def test_payload_normalises_and_bounds_prompt(self):
        self.assertEqual(
            transport._payload("prompt.enhance", {"prompt": "  一把木椅  "}),
            {"prompt": "一把木椅"},
        )

    def test_payload_rejects_bad_prompt(self):
        for bad in ({}, {"prompt": ""}, {"prompt": "   "}, {"prompt": "x" * 1025},
                    {"prompt": 123}, {"prompt": "ok", "extra": 1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                transport._payload("prompt.enhance", bad)

    def test_asset_filter_accepts_collected_and_smart_mesh(self):
        p = transport._payload(
            "assets.list",
            {"type": "smart_mesh", "asset_type": "collected", "offset": 0, "size": 12},
        )
        self.assertEqual(p["type"], "smart_mesh")
        self.assertEqual(p["asset_type"], "collected")


class RouterTests(unittest.TestCase):
    def test_success_flows_through_job_channel(self):
        router, channel, _, events = make_router(
            {"ok": True, "data": {"prompt": "  精雕木椅，北欧风格  "}}
        )
        env = router.dispatch("prompt.enhance", {"prompt": "一把木椅"})
        self.assertTrue(env["ok"])
        self.assertEqual(channel.calls[0][0], "prompt.enhance")
        self.assertEqual(channel.calls[0][1], {"prompt": "一把木椅"})
        result = job_result(events, "job.result")
        self.assertIsNotNone(result)
        self.assertEqual(result["data"]["prompt"], "精雕木椅，北欧风格")

    def test_official_2005_becomes_readable_error(self):
        router, _, _, events = make_router(
            {"ok": False, "error": "request_failed", "httpStatus": 400, "businessCode": 2005}
        )
        router.dispatch("prompt.enhance", {"prompt": "一把木椅"})
        failure = job_result(events, "job.error")
        self.assertIsNotNone(failure)
        self.assertEqual(failure["error"]["code"], "E_STUDIO_UNAVAILABLE")
        self.assertIn("原文未改动", failure["error"]["message"])
        self.assertIn("2005", failure["error"]["message"])

    def test_empty_response_never_becomes_empty_prompt(self):
        router, _, _, events = make_router({"ok": True, "data": {}})
        router.dispatch("prompt.enhance", {"prompt": "一把木椅"})
        failure = job_result(events, "job.error")
        self.assertIsNotNone(failure)
        self.assertIn("原文未改动", failure["error"]["message"])

    def test_invalid_payload_rejected_before_job(self):
        router, channel, _, _ = make_router({"ok": True, "data": {"prompt": "x"}})
        env = router.dispatch("prompt.enhance", {"prompt": "  "})
        self.assertFalse(env["ok"])
        self.assertEqual(env["error"]["code"], "E_BAD_PAYLOAD")
        self.assertEqual(channel.calls, [])

    def test_enhance_is_not_a_paid_action(self):
        router, _, _, _ = make_router({"ok": True, "data": {"prompt": "x"}})
        caps = router.dispatch("app.capabilities", {})["data"]
        self.assertIn("prompt.enhance", caps["actions"])
        self.assertNotIn("prompt.enhance", caps["mutating"])
        self.assertNotIn("prompt.enhance", caps["features"]["paidActions"])

    def test_collected_owner_reaches_asset_service(self):
        router, _, service, events = make_router({"ok": True, "data": {"prompt": "x"}})
        env = router.dispatch(
            "assets.list", {"offset": 0, "size": 12, "assetType": "smart_mesh", "assetFilter": "collected"}
        )
        self.assertTrue(env["ok"])
        self.assertIsNotNone(job_result(events, "job.result"))
        self.assertEqual(service.asset_calls[0]["assetFilter"], "collected")
        self.assertEqual(service.asset_calls[0]["assetType"], "smart_mesh")


if __name__ == "__main__":
    unittest.main()
