"""Unit tests for the dual-region login capability matrix and OV relay."""
import unittest

from tripo_max_ai import login_regions, login_relay_intl, login_scripts_intl


class RegionMatrixTests(unittest.TestCase):
    def test_hosts_and_identity_fields(self):
        self.assertEqual(login_regions.HOSTS,
                         {"cn": "studio.tripo3d.com", "ov": "studio.tripo3d.ai"})
        self.assertEqual(login_regions.identity_label("cn"), "手机号")
        self.assertEqual(login_regions.identity_label("ov"), "邮箱")

    def test_password_only_on_international(self):
        self.assertFalse(login_regions.automatic("cn", "session.login_password"))
        self.assertTrue(login_regions.automatic("ov", "session.login_password"))
        self.assertEqual(login_regions.CN_CAPABILITIES["password"], "blocked")
        self.assertEqual(login_regions.OV_CAPABILITIES["password"], "dom_verified")

    def test_code_ttl_differs(self):
        self.assertEqual(login_regions.code_ttl("cn"), 300)
        self.assertEqual(login_regions.code_ttl("ov"), 600)

    def test_unknown_region_fails(self):
        with self.assertRaises(ValueError):
            login_regions.host("xx")
        with self.assertRaises(ValueError):
            login_regions.capabilities("xx")
        self.assertFalse(login_regions.automatic("xx", "session.login_probe"))

    def test_bridge_is_never_an_automatic_login(self):
        for region in ("cn", "ov"):
            self.assertFalse(login_regions.automatic(region, "session.bridge_connect"))
            self.assertEqual(login_regions.capabilities(region)["bridge"], "cn_only")


class ValidationTests(unittest.TestCase):
    def test_email(self):
        self.assertEqual(login_scripts_intl.validate_email(" a.b+tag@example.com "),
                         "a.b+tag@example.com")
        for bad in ("", "nope", "a@b", "a@@b.com", None, 42, "x" * 130 + "@a.com"):
            with self.assertRaises(ValueError):
                login_scripts_intl.validate_email(bad)

    def test_password_rule(self):
        self.assertEqual(login_scripts_intl.validate_password("Tripo2026max"),
                         "Tripo2026max")
        for bad in ("", "short1", "onlyletters", "12345678", "abc12345\n",
                    "a" * 129 + "1", None, 1234):
            with self.assertRaises(ValueError):
                login_scripts_intl.validate_password(bad)

    def test_password_arguments_are_ordered_and_exact(self):
        args = login_scripts_intl.argument_for(
            "session.login_password",
            {"email": "u@example.com", "password": "Tripo2026max"})
        self.assertEqual(args, ["u@example.com", "Tripo2026max"])
        with self.assertRaises(ValueError):
            login_scripts_intl.argument_for(
                "session.login_password", {"email": "u@example.com",
                                           "password": "Tripo2026max", "extra": 1})
        with self.assertRaises(ValueError):
            login_scripts_intl.declaration_for("session.unknown")

    def test_fixed_declarations_are_constant_strings(self):
        for action in ("session.login_send_code", "session.login_verify_code",
                       "session.login_password"):
            declaration = login_scripts_intl.declaration_for(action)
            self.assertIsInstance(declaration, str)
            self.assertTrue(declaration.startswith("async function("))
            self.assertNotIn("u@example.com", declaration)
            self.assertNotIn("Tripo2026max", declaration)
        self.assertIn("async function(__email__, __password__)",
                      login_scripts_intl.LOGIN_PASSWORD_DECLARATION)

    def test_unverified_second_step_is_explicit(self):
        self.assertTrue(login_scripts_intl.SEND_CODE_FIELD_UNVERIFIED)
        self.assertIn("const pickCode =", login_scripts_intl._HELPERS)
        self.assertIn("ambiguous_field", login_scripts_intl._HELPERS)

    def test_classify_fail_closed(self):
        kind, _ = login_scripts_intl.classify(
            {"ok": False, "error": "dom_changed", "reason": "field_not_found"})
        self.assertEqual(kind, "fallback")
        kind, _ = login_scripts_intl.classify({"ok": False, "error": "auth_failed"})
        self.assertEqual(kind, "fatal")
        kind, _ = login_scripts_intl.classify(
            {"ok": True, "data": {"state": "submitted"}})
        self.assertEqual(kind, "submitted")


class RelayTests(unittest.TestCase):
    def test_password_happy_path(self):
        r = login_relay_intl.LoginRelayIntl(login_relay_intl.MODE_PASSWORD)
        self.assertEqual(r.transition("start")["action"], "request_probe")
        self.assertEqual(r.transition("probe_result", {"kind": "structure_ok"})["state"],
                         "need_password")
        self.assertEqual(r.transition("password_request", {"valid": True})["action"],
                         "request_password")
        self.assertEqual(r.transition("password_result", {"kind": "submitted"})["action"],
                         "verify_assets")

    def test_code_happy_path_and_ttl(self):
        r = login_relay_intl.LoginRelayIntl(login_relay_intl.MODE_CODE)
        r.transition("start")
        r.transition("probe_result", {"kind": "structure_ok"})
        r.transition("send_request", {"valid": True, "now": 100.0})
        r.transition("send_result", {"kind": "code_sent", "now": 100.0})
        self.assertFalse(r.code_expired(650.0))
        self.assertTrue(r.code_expired(701.0))
        self.assertFalse(r.resend_allowed(130.0))
        self.assertTrue(r.resend_allowed(161.0))
        self.assertEqual(r.transition("verify_request", {"valid": True, "now": 110.0})["action"],
                         "request_verify_code")
        self.assertEqual(r.transition("verify_result", {"kind": "submitted"})["action"],
                         "verify_assets")

    def test_failure_reveals_without_retry(self):
        for kind in ("fallback", "fatal"):
            r = login_relay_intl.LoginRelayIntl()
            r.transition("start")
            got = r.transition("probe_result", {"kind": kind, "message": "结构异常"})
            self.assertEqual(got["action"], "reveal")
            self.assertFalse(got["allowRetry"])
            for event in ("start", "send_request", "verify_request", "password_request"):
                self.assertEqual(r.transition(event, {"valid": True})["action"], "none")

    def test_manual_done_recovers(self):
        r = login_relay_intl.LoginRelayIntl()
        r.transition("start")
        r.transition("probe_result", {"kind": "fallback", "message": "x"})
        got = r.transition("manual_done")
        self.assertEqual(got["action"], "verify_assets")
        self.assertFalse(r._requires_human)

    def test_relay_holds_no_credential(self):
        r = login_relay_intl.LoginRelayIntl()
        self.assertFalse(any(k in r.__dict__ for k in ("email", "password", "code", "phone")))
        self.assertTrue(login_relay_intl.NO_AUTO_RETRY)


if __name__ == "__main__":
    unittest.main()
