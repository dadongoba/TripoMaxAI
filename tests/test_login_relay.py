"""Unit tests for the plugin-login experiment (pure logic, no Qt / no Max)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai import login_relay, login_scripts  # noqa: E402


PHONE = {"type": "text", "placeholder": "请输入您的手机号以继续",
         "inputmode": "numeric", "maxlength": "11"}
CODE = {"type": "text", "placeholder": "验证码"}


class LocatorTests(unittest.TestCase):
    def test_two_unique_anchors(self):
        ok, reason, diag = login_relay.locate_fields([PHONE, CODE])
        self.assertTrue(ok, reason)
        self.assertGreater(diag["phoneScore"], diag["codeScore"])

    def test_tie_fails_closed(self):
        duplicate = dict(PHONE, id="other")
        ok, reason, _ = login_relay.locate_fields([PHONE, CODE, duplicate])
        self.assertFalse(ok)
        self.assertEqual(reason, "ambiguous_field")

    def test_surprise_password_fails_closed(self):
        ok, reason, _ = login_relay.locate_fields([PHONE, CODE, {"type": "password"}])
        self.assertFalse(ok)
        self.assertEqual(reason, "unexpected_password_field")

    def test_missing_code_fails_closed(self):
        ok, reason, _ = login_relay.locate_fields([PHONE])
        self.assertFalse(ok)
        self.assertEqual(reason, "field_not_found")

    def test_structural_hints_alone_are_not_enough(self):
        weak = {"type": "text", "placeholder": "请输入内容",
                "inputmode": "numeric", "maxlength": "11"}
        ok, reason, _ = login_relay.locate_fields([weak, CODE])
        self.assertFalse(ok)
        self.assertEqual(reason, "field_not_found")


class ValidationTests(unittest.TestCase):
    def test_phone(self):
        self.assertEqual(login_scripts.validate_phone("13800138000"), "13800138000")
        for bad in ("", "12345", "1380013800a", None, 13800138000):
            with self.assertRaises(ValueError):
                login_scripts.validate_phone(bad)

    def test_code(self):
        self.assertEqual(login_scripts.validate_code("012345"), "012345")
        for bad in ("", "12345", "abcdef", None, 123456):
            with self.assertRaises(ValueError):
                login_scripts.validate_code(bad)

    def test_arguments_only_accept_one_field(self):
        with self.assertRaises(ValueError):
            login_scripts.argument_for("session.login_send_code", {"phone": "13800138000", "js": "x"})
        with self.assertRaises(ValueError):
            login_scripts.declaration_for("session.any_other_action")
        self.assertNotIn("13800138000", login_scripts.LOGIN_SEND_CODE_DECLARATION)


class RelayTests(unittest.TestCase):
    def _happy(self):
        r = login_relay.LoginRelay()
        for event, payload in [("start", {}),
                               ("probe_result", {"kind": "structure_ok"}),
                               ("send_request", {"valid": True, "now": 100.0}),
                               ("send_result", {"kind": "code_sent", "now": 100.0}),
                               ("verify_request", {"valid": True, "now": 110.0})]:
            r.transition(event, payload)
        return r

    def test_happy_path(self):
        r = login_relay.LoginRelay()
        self.assertEqual(r.transition("start")["action"], "request_probe")
        self.assertEqual(r.transition("probe_result", {"kind": "structure_ok"})["action"], "none")
        self.assertEqual(r.transition("send_request", {"valid": True, "now": 100.0})["action"],
                         "request_send_code")
        self.assertEqual(r.transition("send_result", {"kind": "code_sent", "now": 100.0})["action"],
                         "none")
        self.assertEqual(r.transition("verify_request", {"valid": True, "now": 110.0})["action"],
                         "request_verify_code")
        self.assertEqual(r.transition("verify_result", {"kind": "submitted"})["action"],
                         "verify_assets")

    def test_dom_changed_escalates_and_stops(self):
        for kind in ("fallback", "fatal"):
            r = login_relay.LoginRelay()
            r.transition("start")
            got = r.transition("probe_result", {"kind": kind, "message": "结构异常"})
            self.assertEqual(got["action"], "reveal")
            self.assertFalse(got["allowRetry"])
            for event in ("start", "probe_result", "send_request", "verify_request"):
                self.assertEqual(r.transition(event, {"valid": True})["action"], "none")

    def test_rate_limit_and_unknown_result(self):
        for kind in ("rate_limited", "unknown_new_error"):
            r = login_relay.LoginRelay()
            r.transition("start")
            r.transition("probe_result", {"kind": "structure_ok"})
            kind_mapped, _ = login_scripts.classify({"ok": False, "error": kind})
            got = r.transition("send_result", {"kind": kind_mapped})
            self.assertEqual(got["action"], "reveal")

    def test_cooldown_and_expiry(self):
        r = self._happy()
        self.assertFalse(r.resend_allowed(130.0))
        self.assertTrue(r.resend_allowed(161.0))
        self.assertFalse(r.code_expired(110.0))
        got = r.transition("verify_request", {"valid": True, "now": 401.0})
        self.assertEqual(got["action"], "reveal")

    def test_zero_timestamp_is_not_replaced_by_clock(self):
        r = login_relay.LoginRelay()
        r.transition("start")
        r.transition("probe_result", {"kind": "structure_ok"})
        r.transition("send_request", {"valid": True, "now": 0.0})
        r.transition("send_result", {"kind": "code_sent", "now": 0.0})
        self.assertEqual(r.last_send_at, 0.0)
        self.assertTrue(r.code_expired(301.0))

    def test_manual_done_confirms_without_new_code(self):
        r = login_relay.LoginRelay()
        got = r.transition("manual_done")
        self.assertEqual(got["action"], "verify_assets")

    def test_classify_unknown_state(self):
        self.assertEqual(login_scripts.classify({"ok": True, "data": {"state": "mystery"}})[0],
                         "fallback")
        self.assertEqual(login_scripts.classify("garbage")[0], "fallback")


if __name__ == "__main__":
    unittest.main()
