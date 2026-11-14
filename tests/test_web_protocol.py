"""M1 契约层 + M2 资产只读链路的离线单测。

不碰 3ds Max、不碰 Qt、不碰 CDP、不发起任何付费请求：
- 路由与信封：纯函数
- job 通道：同步 runner 注入，事件收集到列表
- 资产服务：假 channel 注入，只验证归一化与错误映射
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai.ui.web import protocol  # noqa: E402
from tripo_max_ai.ui.web.commands import (  # noqa: E402
    AssetsService,
    CommandRouter,
)
from tripo_max_ai.ui.web.protocol import CommandError  # noqa: E402


def sync_runner(task):
    task()


class FakeService:
    """记录参数并返回固定一页资产。"""

    def __init__(self, items=None, total=2):
        self.calls = []
        self._items = items if items is not None else [_asset("aaa11111"), _asset("bbb22222")]
        self._total = total

    def list_assets(self, offset, size, asset_type, asset_filter):
        self.calls.append(
            {"offset": offset, "size": size, "assetType": asset_type, "assetFilter": asset_filter}
        )
        return {
            "items": self._items,
            "offset": offset,
            "size": size,
            "total": self._total,
            "hasMore": (offset + len(self._items)) < self._total,
            "maxAssets": 100,
            "source": "studio-session",
            "readOnly": True,
        }


def _asset(pid, name="资产"):
    return {
        "projectId": pid,
        "shortId": pid[:8],
        "name": name,
        "isOwner": True,
        "status": "success",
        "type": "model",
        "rigType": "",
        "flags": {"rigged": False, "segmented": False, "textured": True, "smartMesh": False},
    }


class BrokenService:
    def list_assets(self, **kwargs):
        raise CommandError("E_STUDIO_UNAVAILABLE", "Studio 页面尚未就绪", retryable=True)


class EnvelopeTests(unittest.TestCase):
    def test_ok_envelope_shape(self):
        env = protocol.envelope_ok({"a": 1})
        self.assertEqual(env, {"ok": True, "data": {"a": 1}})

    def test_job_envelope_carries_job_id(self):
        env = protocol.envelope_job("abc123", action="assets.list")
        self.assertTrue(env["ok"])
        self.assertEqual(env["jobId"], "abc123")
        self.assertIsNone(env["data"])

    def test_error_envelope_marks_retryable(self):
        env = protocol.envelope_error("E_TIMEOUT", "超时")
        self.assertFalse(env["ok"])
        self.assertTrue(env["error"]["retryable"])
        self.assertFalse(protocol.envelope_error("E_BAD_PAYLOAD", "参数错")["error"]["retryable"])

    def test_unknown_error_code_folds_to_internal(self):
        exc = CommandError("E_WHATEVER", "x")
        self.assertEqual(exc.code, "E_INTERNAL")

    def test_event_whitelist(self):
        self.assertEqual(protocol.event("job.result", {"a": 1})["name"], "job.result")
        with self.assertRaises(CommandError):
            protocol.event("job.made-up")


class ValidationTests(unittest.TestCase):
    def test_pick_int_rejects_bool(self):
        with self.assertRaises(CommandError):
            protocol.pick_int({"size": True}, "size", 1, 20)

    def test_pick_int_rejects_out_of_range(self):
        with self.assertRaises(CommandError):
            protocol.pick_int({"size": 21}, "size", 1, 20)

    def test_pick_int_default(self):
        self.assertEqual(protocol.pick_int({}, "offset", 0, 100, 0), 0)

    def test_pick_enum(self):
        self.assertEqual(protocol.pick_enum({"t": "all"}, "t", ("all", "rigged"), "all"), "all")
        with self.assertRaises(CommandError):
            protocol.pick_enum({"t": "nope"}, "t", ("all", "rigged"))

    def test_reject_unknown_fields(self):
        with self.assertRaises(CommandError):
            protocol.reject_unknown({"x": 1}, ("y",))


class RouterTests(unittest.TestCase):
    def make_router(self, service=None):
        events = []
        router = CommandRouter(
            service=service,
            emit=lambda name, payload: events.append((name, payload)),
            runner=sync_runner,
        )
        return router, events

    def test_unknown_action(self):
        router, _ = self.make_router()
        env = router.dispatch("app.nope", {})
        self.assertEqual(env["error"]["code"], "E_BAD_ACTION")

    def test_non_dict_payload(self):
        router, _ = self.make_router()
        env = router.dispatch("app.ping", ["nope"])
        self.assertEqual(env["error"]["code"], "E_BAD_PAYLOAD")

    def test_ping_and_capabilities(self):
        router, _ = self.make_router()
        self.assertTrue(router.dispatch("app.ping", {})["data"]["pong"])
        caps = router.dispatch("app.capabilities", {})["data"]
        self.assertIn("assets.list", caps["actions"])
        self.assertIn("app.job", caps["actions"])
        # M3a 起不再是空集合：导出/导入都是写操作，导出还会计费；M3b 追加生成与
        # 生成后导出。这两条断言就是「付费面」的护栏——加写动作必须同时改这里，
        # 逼着人想清楚「这个动作会不会花用户的钱」。
        self.assertEqual(
            caps["mutating"],
            [
                "asset.export", "asset.import", "asset.resume",
                "model.export", "model.generate",
            ],
        )
        self.assertEqual(
            caps["features"]["paidActions"],
            ["asset.export", "asset.resume", "model.export", "model.generate"],
        )
        self.assertIn("job.result", caps["events"])
        self.assertIn("job.progress", caps["events"])

    def test_handler_exception_becomes_internal(self):
        router, _ = self.make_router()

        def boom(_payload):
            raise RuntimeError("炸了")

        router._register("app.boom", boom)
        env = router.dispatch("app.boom", {})
        self.assertEqual(env["error"]["code"], "E_INTERNAL")
        self.assertNotIn("Traceback", env["error"]["message"])

    def test_assets_list_without_service(self):
        router, _ = self.make_router(service=None)
        env = router.dispatch("assets.list", {})
        # 慢动作即便业务失败也先拿 jobId，错误经 job.error 回推
        self.assertTrue(env["ok"])
        self.assertTrue(env["jobId"])

    def test_assets_list_returns_job_and_event(self):
        service = FakeService()
        router, events = self.make_router(service=service)
        env = router.dispatch("assets.list", {"offset": 0, "size": 12})
        self.assertTrue(env["ok"])
        job_id = env["jobId"]
        self.assertEqual(len(service.calls), 1)
        self.assertEqual(service.calls[0]["size"], 12)
        self.assertEqual(service.calls[0]["assetFilter"], "mine")

        names = [name for name, _ in events]
        self.assertIn("job.result", names)
        payload = dict(events)["job.result"]
        self.assertEqual(payload["jobId"], job_id)
        self.assertEqual(len(payload["data"]["items"]), 2)
        self.assertEqual(router.job_state(job_id)["state"], "done")

    def test_assets_list_maps_service_error_to_job_error(self):
        router, events = self.make_router(service=BrokenService())
        env = router.dispatch("assets.list", {})
        payload = dict(events)["job.error"]
        self.assertEqual(payload["jobId"], env["jobId"])
        self.assertEqual(payload["error"]["code"], "E_STUDIO_UNAVAILABLE")
        self.assertTrue(payload["error"]["retryable"])

    def test_assets_list_rejects_unknown_field(self):
        service = FakeService()
        router, events = self.make_router(service=service)
        env = router.dispatch("assets.list", {"bogus": 1})
        payload = dict(events)["job.error"]
        self.assertEqual(payload["jobId"], env["jobId"])
        self.assertEqual(payload["error"]["code"], "E_BAD_PAYLOAD")
        self.assertEqual(service.calls, [])

    def test_assets_list_rejects_bad_enum(self):
        router, events = self.make_router(service=FakeService())
        router.dispatch("assets.list", {"assetType": "乱写"})
        self.assertEqual(dict(events)["job.error"]["error"]["code"], "E_BAD_PAYLOAD")

    def test_app_job_reads_record(self):
        router, events = self.make_router(service=FakeService())
        job_id = router.dispatch("assets.list", {})["jobId"]
        env = router.dispatch("app.job", {"jobId": job_id})
        self.assertEqual(env["data"]["state"], "done")
        self.assertEqual(env["data"]["action"], "assets.list")
        self.assertEqual(router.dispatch("app.job", {"jobId": "nope"})["error"]["code"], "E_BAD_PAYLOAD")


class AssetsServiceTests(unittest.TestCase):
    class Channel:
        def __init__(self, reply):
            self.reply = reply
            self.calls = []

        def call(self, action, payload, timeout=None):
            self.calls.append((action, payload))
            return self.reply

    def service_with(self, reply):
        channel = self.Channel(reply)
        return AssetsService(channel_factory=lambda: channel), channel

    def test_normalizes_projects(self):
        service, channel = self.service_with(
            {
                "ok": True,
                "data": {
                    "total": 27,
                    "max_assets": 200,
                    "projects": [
                        {
                            "project_id": "abcdef123456",
                            "name": "机甲",
                            "is_owner": True,
                            "status": "success",
                            "type": "model",
                            "rig_type": "biped",
                            "flags": {"rigged": True, "textured": None, "smart_mesh": False},
                        }
                    ],
                },
            }
        )
        page = service.list_assets(offset=0, size=12, asset_type="all", asset_filter="mine")
        self.assertEqual(page["total"], 27)
        self.assertTrue(page["hasMore"])
        self.assertTrue(page["readOnly"])
        item = page["items"][0]
        self.assertEqual(item["projectId"], "abcdef123456")
        self.assertEqual(item["shortId"], "abcdef12")
        self.assertTrue(item["flags"]["rigged"])
        self.assertFalse(item["flags"]["smartMesh"])
        action, payload = channel.calls[0]
        self.assertEqual(action, "assets.list")
        self.assertEqual(payload["type"], "all")
        self.assertEqual(payload["asset_type"], "mine")

    def test_business_error_maps_to_not_logged_in(self):
        service, _ = self.service_with({"ok": False, "error": "authentication_or_permission_required"})
        with self.assertRaises(CommandError) as ctx:
            service.list_assets(offset=0, size=12, asset_type="all", asset_filter="mine")
        self.assertEqual(ctx.exception.code, "E_NOT_LOGGED_IN")

    def test_schema_change_is_retryable(self):
        service, _ = self.service_with({"ok": False, "error": "response_schema_changed"})
        with self.assertRaises(CommandError) as ctx:
            service.list_assets(offset=0, size=12, asset_type="all", asset_filter="mine")
        self.assertEqual(ctx.exception.code, "E_STUDIO_UNAVAILABLE")
        self.assertTrue(ctx.exception.retryable)

    def test_bad_shape(self):
        service, _ = self.service_with({"ok": True, "data": {"nope": 1}})
        with self.assertRaises(CommandError) as ctx:
            service.list_assets(offset=0, size=12, asset_type="all", asset_filter="mine")
        self.assertEqual(ctx.exception.code, "E_STUDIO_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
