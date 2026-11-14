"""M3c 面板内登录的离线单测（无 CDP、无浏览器、不发短信）。

钉死三条不能靠观察发现的规则：

1. **格式错误不许碰浏览器**：手机号/验证码不合法时，channel 一次都不能被调用
   （调用就意味着往官网页面写了东西）。
2. **凭据不进任何输出**：状态、异常消息、job 错误里都不能出现手机号/验证码。
3. **失败必须转人工**：DOM 结构不符、站点拒绝、验证码超时，都要调用 reveal
   把窗口显示出来，而不是静默失败或自动重试。
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tripo_max_ai.ui.web import auth  # noqa: E402
from tripo_max_ai.ui.web.auth import AuthError, AuthService  # noqa: E402
from tripo_max_ai.ui.web.commands import CommandRouter  # noqa: E402

PHONE = "13800138000"
CODE = "123456"
PAGES = [{"host": "studio.tripo3d.com", "url": "https://studio.tripo3d.com/workspace/generate"}]


class FakeLink:
    """记录每一次 channel 调用，按 action 返回预置回复。"""

    def __init__(self, replies=None):
        self.calls = []
        self._replies = dict(replies or {})

    def call(self, action, payload=None, timeout=None):
        self.calls.append((action, dict(payload or {})))
        reply = self._replies.get(action)
        if reply is None:
            return {"ok": True, "data": {}}
        if callable(reply):
            return reply(payload or {})
        return reply

    def actions(self):
        return [name for name, _ in self.calls]


def make_service(link=None, pages=None, region="cn", ensure=None, reveal=None,
                 probe_login=None):
    link = link or FakeLink()
    calls = {"ensure": [], "reveal": 0}

    def _ensure(region_name):
        calls["ensure"].append(region_name)
        if ensure is not None:
            return ensure(region_name)
        return {"ok": True, "data": {"browserReady": True}}

    def _reveal():
        calls["reveal"] += 1
        return True if reveal is None else bool(reveal)

    service = AuthService(
        port=9223,
        region="",
        pages=(lambda: [] if pages is None else pages),
        detect=(lambda: region),
        ensure=_ensure,
        reveal=_reveal,
        link_factory=lambda: link,
        probe_login=probe_login,
    )
    return service, link, calls


class AuthStateTests(unittest.TestCase):

    def test_no_page_means_need_browser_and_no_command(self):
        service, link, _ = make_service(pages=[], region="")
        data = service.state()
        self.assertEqual(data["stage"], auth.STAGE_NEED_BROWSER)
        self.assertFalse(data["loggedIn"])
        self.assertFalse(data["browserReady"])
        self.assertEqual(link.calls, [], "没有页面时不该向数据层发任何命令")

    def test_logged_out_page_means_need_phone(self):
        link = FakeLink({
            "assets.list": {"ok": False, "error": "authentication_or_permission_required"},
        })
        service, _, _ = make_service(link=link)
        data = service.state()
        self.assertEqual(data["stage"], auth.STAGE_NEED_PHONE)
        self.assertFalse(data["loggedIn"])
        self.assertEqual(data["identity"], "phone")

    def test_logged_in_reports_total(self):
        link = FakeLink({"assets.list": {"ok": True, "data": {"projects": [], "total": 7}}})
        service, _, _ = make_service(link=link)
        data = service.state()
        self.assertEqual(data["stage"], auth.STAGE_LOGGED_IN)
        self.assertTrue(data["loggedIn"])
        self.assertEqual(data["total"], 7)

    def test_page_not_ready_is_manual_not_phone_form(self):
        # 页面刚打开、Nuxt 还没渲染时 assets 会报 session_unavailable。
        # 这时候不能显示"输手机号"——用户输了也填不进去。
        link = FakeLink({"assets.list": {"ok": False, "error": "session_unavailable"}})
        service, _, _ = make_service(link=link)
        data = service.state()
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertTrue(data["message"])

    def test_event_page_manual_message_points_to_workspace(self):
        # 真机故障的另一半：manual 卡只说"页面尚未就绪"，用户不知道下一步。
        # 必须告诉他：标签页不在工作台，重新检测会自动回去。
        link = FakeLink({"assets.list": {"ok": False, "error": "session_unavailable"}})
        event_pages = [{"host": "studio.tripo3d.com",
                        "url": "https://studio.tripo3d.com/event/three-body-warship"}]
        service, _, _ = make_service(link=link, pages=event_pages)
        data = service.state()
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertIn("不在工作台", data["message"])
        self.assertIn("重新检测", data["message"])

    def test_international_region_is_not_auto(self):
        service, _, _ = make_service(region="ov")
        data = service.state()
        self.assertFalse(data["auto"], "国际站没有可代填的表单，不许显示自动化入口")
        self.assertEqual(data["identity"], "email")


class AuthBeginTests(unittest.TestCase):

    def test_starts_hidden_browser_when_none(self):
        regions = iter(["", "cn"])

        def detect():
            return next(regions, "cn")

        calls = {"ensure": []}

        def ensure(region_name):
            calls["ensure"].append(region_name)
            return {"ok": True}

        service = AuthService(
            port=9223, region="", pages=lambda: [], detect=detect,
            ensure=ensure, reveal=lambda: True,
            link_factory=lambda: FakeLink({
                "assets.list": {"ok": False, "error": "authentication_or_permission_required"},
                "session.login_probe": {"ok": True, "data": {"state": "structure_ok"}},
            }),
        )
        data = service.begin()
        self.assertEqual(calls["ensure"], ["cn"])
        self.assertEqual(data["stage"], auth.STAGE_NEED_PHONE)

    def test_browser_start_failure_is_reported(self):
        service, _, _ = make_service(
            pages=[], region="",
            ensure=lambda region: {"ok": False, "error": "cdp_port_busy"},
        )
        with self.assertRaises(AuthError) as ctx:
            service.begin()
        self.assertEqual(ctx.exception.code, "E_BROWSER_UNAVAILABLE")
        self.assertIn("端口", ctx.exception.message)

    def test_already_logged_in_does_not_start_browser(self):
        link = FakeLink({"assets.list": {"ok": True, "data": {"total": 3}}})
        service, _, calls = make_service(link=link)
        data = service.begin()
        self.assertEqual(data["stage"], auth.STAGE_LOGGED_IN)
        self.assertEqual(calls["ensure"], [], "已登录时不该再拉起浏览器")

    def test_opens_login_modal_when_form_missing(self):
        # 未登录时工作台是游客态：页面正常、没有表单。必须由插件自己点开
        # 「注册/登录」，否则用户又得回浏览器手动点一次——那就白做了。
        seen = {"probe": 0}

        def probe_reply(payload):
            seen["probe"] += 1
            if seen["probe"] == 1:
                return {"ok": False, "error": "dom_changed", "reason": "field_not_found"}
            return {"ok": True, "data": {"state": "structure_ok"}}

        link = FakeLink({
            "assets.list": {"ok": False, "error": "authentication_or_permission_required"},
            "session.login_probe": probe_reply,
            "session.login_open": {"ok": True, "data": {"state": "modal_open"}},
        })
        service, _, calls = make_service(link=link)
        data = service.begin()
        self.assertEqual(data["stage"], auth.STAGE_NEED_PHONE)
        self.assertIn("session.login_open", link.actions())
        self.assertEqual(calls["reveal"], 0, "能自动点开就不该弹窗")

    def test_missing_login_entry_falls_back_to_manual(self):
        link = FakeLink({
            "assets.list": {"ok": False, "error": "authentication_or_permission_required"},
            "session.login_probe": {"ok": False, "error": "dom_changed",
                                    "reason": "field_not_found"},
            "session.login_open": {"ok": False, "error": "button_not_found"},
        })
        service, _, calls = make_service(link=link)
        data = service.begin()
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertEqual(data["reason"], "button_not_found")
        self.assertIn("注册/登录", data["message"])
        self.assertEqual(calls["reveal"], 1)

    def test_structure_mismatch_reveals_window(self):
        link = FakeLink({
            "assets.list": {"ok": False, "error": "authentication_or_permission_required"},
            "session.login_probe": {"ok": False, "error": "dom_changed"},
        })
        service, _, calls = make_service(link=link)
        data = service.begin()
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertTrue(data["fallback"])
        self.assertTrue(data["revealed"])
        self.assertEqual(calls["reveal"], 1, "结构不符必须把窗口显示出来")
        self.assertEqual(data["reason"], "dom_changed")

    def test_event_page_is_navigated_back_to_workspace(self):
        # 真机复现的故障：标签页停在活动页（/event/...），assets 探口不存在，
        # 登录态只能判 unknown，旧逻辑直接转人工——用户对着"没找到窗口"发呆。
        # 正确做法：插件自己把标签页导航回工作台，再判一次。
        seen = {"n": 0}

        def probe():
            seen["n"] += 1
            if seen["n"] == 1:
                return "unknown", {"reason": "Studio 页面尚未就绪"}
            return "out", {}

        link = FakeLink({
            "session.workspace": {"ok": True, "data": {"browserState": "workspace_opened"}},
            "session.login_probe": {"ok": True, "data": {"state": "structure_ok"}},
        })
        event_pages = [{"host": "studio.tripo3d.com",
                        "url": "https://studio.tripo3d.com/event/three-body-warship"}]
        service, _, calls = make_service(link=link, pages=event_pages, probe_login=probe)
        data = service.begin()
        self.assertIn(("session.workspace", {"module": "generate", "reveal": False}),
                      link.calls, "必须导航回工作台，且不许弹窗")
        self.assertEqual(data["stage"], auth.STAGE_NEED_PHONE)
        self.assertEqual(calls["reveal"], 0)

    def test_workspace_page_does_not_trigger_navigation(self):
        # 页面明明在工作台上、只是首屏没加载完：不许乱导航（会打断正常加载）。
        seen = {"n": 0}

        def probe():
            seen["n"] += 1
            if seen["n"] == 1:
                return "unknown", {"reason": "Studio 页面尚未就绪"}
            return "out", {}

        link = FakeLink({
            "session.login_probe": {"ok": True, "data": {"state": "structure_ok"}},
        })
        workspace_pages = [{"host": "studio.tripo3d.com",
                            "url": "https://studio.tripo3d.com/workspace/generate"}]
        service, _, _ = make_service(link=link, pages=workspace_pages, probe_login=probe)
        data = service.begin()
        self.assertNotIn("session.workspace", link.actions())
        self.assertEqual(data["stage"], auth.STAGE_NEED_PHONE)
        self.assertGreaterEqual(seen["n"], 2, "在工作台上必须等首屏，而不是导航")

    def test_navigation_failure_still_falls_back_to_manual(self):
        saved = (auth.RECOVER_WAIT_SECONDS, auth.BOOT_WAIT_SECONDS)
        auth.RECOVER_WAIT_SECONDS = auth.BOOT_WAIT_SECONDS = 0.05
        try:
            link = FakeLink({
                "session.workspace": {"ok": False, "error": "workspace_navigation_failed"},
            })
            service, _, _ = make_service(
                link=link, probe_login=lambda: ("unknown", {"reason": "x"})
            )
            data = service.begin()
        finally:
            auth.RECOVER_WAIT_SECONDS, auth.BOOT_WAIT_SECONDS = saved
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertTrue(data["fallback"])


class AuthSendCodeTests(unittest.TestCase):

    def test_bad_phone_never_touches_browser(self):
        service, link, calls = make_service()
        for bad in ("12345", "", "1380013800a", "138001380001"):
            with self.subTest(phone=bad):
                with self.assertRaises(AuthError) as ctx:
                    service.send_code(bad)
                self.assertEqual(ctx.exception.code, "E_BAD_PAYLOAD")
        self.assertEqual(link.calls, [], "格式错误的手机号绝不允许写入官网页面")
        self.assertEqual(calls["reveal"], 0)

    def test_only_phone_travels_to_data_layer(self):
        link = FakeLink({"session.login_send_code": {"ok": True, "data": {"state": "code_sent"}}})
        service, _, _ = make_service(link=link)
        data = service.send_code(PHONE)
        self.assertEqual(data["stage"], auth.STAGE_CODE_SENT)
        self.assertEqual(
            link.calls, [("session.login_send_code", {"phone": PHONE})],
            "登录脚本只接受一个 CDP 参数值，多传字段会被 worker 拒绝",
        )
        self.assertNotIn(PHONE, json.dumps(data, ensure_ascii=False), "手机号不许进返回值")

    def test_site_rejection_falls_back_to_manual(self):
        link = FakeLink({"session.login_send_code": {"ok": False, "error": "rate_limited"}})
        service, _, calls = make_service(link=link)
        data = service.send_code(PHONE)
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertTrue(data["fallback"])
        self.assertIn("频繁", data["message"])
        self.assertEqual(calls["reveal"], 1)

    def test_structure_changed_on_send_also_reveals(self):
        link = FakeLink({"session.login_send_code": {"ok": False, "error": "field_not_found"}})
        service, _, calls = make_service(link=link)
        data = service.send_code(PHONE)
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertEqual(data["reason"], "field_not_found")
        self.assertIn("结构已变化", data["message"])
        self.assertEqual(calls["reveal"], 1)


class AuthVerifyTests(unittest.TestCase):

    def setUp(self):
        self._poll = auth.VERIFY_POLL_SECONDS
        self._wait = auth.VERIFY_WAIT_SECONDS
        auth.VERIFY_POLL_SECONDS = 0.01
        auth.VERIFY_WAIT_SECONDS = 1.0

    def tearDown(self):
        auth.VERIFY_POLL_SECONDS = self._poll
        auth.VERIFY_WAIT_SECONDS = self._wait

    def test_bad_code_never_touches_browser(self):
        service, link, _ = make_service()
        for bad in ("12345", "abcdef", "", "1234567"):
            with self.subTest(code=bad):
                with self.assertRaises(AuthError) as ctx:
                    service.verify(bad)
                self.assertEqual(ctx.exception.code, "E_BAD_PAYLOAD")
        self.assertEqual(link.calls, [])

    def test_success_waits_for_session_to_land(self):
        link = FakeLink({"session.login_verify_code": {"ok": True, "data": {"state": "submitted"}}})
        seen = {"n": 0}

        def probe():
            seen["n"] += 1
            if seen["n"] < 3:  # 页面整页跳转期间会有两次探测不到
                return "unknown", {"reason": "Studio 页面尚未就绪"}
            return "in", {"total": 42}

        service, _, _ = make_service(link=link, probe_login=probe)
        data = service.verify(CODE)
        self.assertEqual(data["stage"], auth.STAGE_LOGGED_IN)
        self.assertEqual(data["total"], 42)
        self.assertNotIn(CODE, json.dumps(data, ensure_ascii=False))

    def test_never_confirmed_falls_back_to_manual(self):
        link = FakeLink({"session.login_verify_code": {"ok": True, "data": {"state": "submitted"}}})
        service, _, calls = make_service(link=link, probe_login=lambda: ("out", {}))
        data = service.verify(CODE)
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertEqual(calls["reveal"], 1)
        self.assertFalse(data["loggedIn"])

    def test_begin_waits_for_page_to_load(self):
        # 首次启动：页面还在渲染，assets 先报 session_unavailable（unknown）。
        # 这时候必须等，不能判成"结构异常"把窗口弹出来——那观感是插件坏了。
        seen = {"n": 0}

        def probe():
            seen["n"] += 1
            if seen["n"] == 1:
                return "unknown", {"reason": "Studio 页面尚未就绪"}
            return "out", {}

        link = FakeLink({"session.login_probe": {"ok": True, "data": {"state": "structure_ok"}}})
        service, _, calls = make_service(link=link, probe_login=probe)
        data = service.begin()
        self.assertEqual(data["stage"], auth.STAGE_NEED_PHONE)
        self.assertEqual(calls["reveal"], 0, "页面加载中不该弹窗")
        self.assertGreaterEqual(seen["n"], 2, "必须重试探测而不是一次定论")

    def test_submission_rejected_falls_back(self):
        link = FakeLink({"session.login_verify_code": {"ok": False, "error": "invalid_code"}})
        service, _, calls = make_service(link=link)
        data = service.verify(CODE)
        self.assertEqual(data["stage"], auth.STAGE_MANUAL)
        self.assertIn("官网拒绝", data["message"])
        self.assertEqual(data["reason"], "invalid_code")
        self.assertEqual(calls["reveal"], 1)


class RouterAuthTests(unittest.TestCase):
    """契约层：action 白名单、同步校验、job 通道。"""

    def _router(self, service):
        events = []
        router = CommandRouter(
            auth=service,
            emit=lambda name, payload: events.append((name, payload)),
            runner=lambda task: task(),
        )
        return router, events

    def test_actions_registered(self):
        service, _, _ = make_service()
        router, _ = self._router(service)
        for action in ("auth.state", "auth.begin", "auth.send_code",
                       "auth.verify", "auth.reveal"):
            self.assertIn(action, router.actions)

    def test_bad_payload_rejected_synchronously(self):
        service, link, _ = make_service()
        router, events = self._router(service)
        envelope = router.dispatch("auth.send_code", {"phone": "12345"})
        self.assertFalse(envelope["ok"])
        self.assertEqual(envelope["error"]["code"], "E_BAD_PAYLOAD")
        self.assertEqual(link.calls, [])
        self.assertEqual(events, [], "参数错不该产生 job")

    def test_unknown_field_rejected(self):
        service, _, _ = make_service()
        router, _ = self._router(service)
        envelope = router.dispatch("auth.verify", {"code": CODE, "phone": PHONE})
        self.assertEqual(envelope["error"]["code"], "E_BAD_PAYLOAD")

    def test_slow_actions_use_job_channel(self):
        service, _, _ = make_service(pages=[], region="")
        router, events = self._router(service)
        envelope = router.dispatch("auth.state", {})
        self.assertTrue(envelope.get("jobId"))
        names = [name for name, _ in events]
        self.assertIn("job.result", names)
        result = [payload for name, payload in events if name == "job.result"][0]
        self.assertEqual(result["data"]["stage"], auth.STAGE_NEED_BROWSER)

    def test_login_errors_are_not_retryable(self):
        # 数据层炸掉（解释器缺失、CDP 断开）也不能给「重试」按钮：
        # 重试等于再发一次短信验证码，站点会按风控处理。
        def boom(payload):
            raise RuntimeError("websocket 断了")

        service, _, _ = make_service(link=FakeLink({"session.login_send_code": boom}))
        router, events = self._router(service)
        envelope = router.dispatch("auth.send_code", {"phone": PHONE})
        self.assertTrue(envelope.get("jobId"))
        errors = [payload for name, payload in events if name == "job.error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["error"]["code"], "E_STUDIO_UNAVAILABLE")
        self.assertFalse(errors[0]["error"]["retryable"], "登录失败重试=二次发码")

    def test_capabilities_advertise_login(self):
        service, _, _ = make_service()
        router, _ = self._router(service)
        caps = router.dispatch("app.capabilities", {})["data"]
        login = caps["features"]["login"]
        self.assertEqual(login["autoRegions"], ["cn"])
        self.assertTrue(login["background"])
        self.assertIn("auth.verify", login["actions"])


if __name__ == "__main__":
    unittest.main()
