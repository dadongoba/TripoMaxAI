"""Single source of truth for the domestic / international login capability matrix.

Evidence, not aspiration:

* CN  - verification/login-page-probe-0.6.2.json (three-stage read-only DOM probe)
* OV  - verification/login-page-probe-intl-0.6.2.json (four-stage read-only DOM probe)
        plus the official Tripo Help Center for code lifetime / OAuth list.
* OV reachability - verification/studio-intl-readonly-0.6.2.json. The international
  site needs the local proxy kernel and a browser-like UA; the plugin's real
  (headed) 9223 session is not subject to this probe-only constraint.

"human_window_only" means the plugin shows a button that calls session.reveal;
it never types a credential into a third-party OAuth flow. "blocked" means the
official site does not offer that entry, so the plugin must not invent one.
"""
from __future__ import annotations

HOSTS = {"cn": "studio.tripo3d.com", "ov": "studio.tripo3d.ai"}

CN_CAPABILITIES = {
    "identityField": "phone",
    "phoneCode": "dom_verified",           # phone + 6-digit SMS code on the same modal
    "password": "blocked",                 # three-stage probe: no password entry exists
    "thirdParty": "human_window_only",     # WeChat only
    "bridge": "cn_only",                   # official DCC Bridge toggle
    "codeTtlSeconds": 300,                 # CN help page: SMS code ~5 min
    "resendCooldownSeconds": 60,
    "evidence": "verification/login-page-probe-0.6.2.json",
}

OV_CAPABILITIES = {
    "identityField": "email",
    "emailPassword": "dom_verified",       # email + password inputs, "继续" submit
    "emailCode": "first_step_verified",    # email input + "发送验证码" seen; the
                                           # code input appears only AFTER a real
                                           # send, which a read-only probe must not
                                           # trigger -> locate with fail-closed anchors
    "password": "dom_verified",
    "thirdParty": "human_window_only",     # 6 OAuth providers; RFC 8252 + popups
    "bridge": "cn_only",                   # UI shows a DCC Bridge button, but the
                                           # official integration is CN-only and
                                           # remains gated in the worker
    "codeTtlSeconds": 600,                 # international help page: 10 min
    "resendCooldownSeconds": 60,
    "evidence": "verification/login-page-probe-intl-0.6.2.json",
}

# What the plugin is allowed to do automatically, per region.
AUTOMATIC_ACTIONS = {
    "cn": ("session.login_open", "session.login_probe", "session.login_send_code",
           "session.login_verify_code"),
    "ov": ("session.login_probe", "session.login_send_code",
           "session.login_verify_code", "session.login_password"),
}

# Never automated anywhere.
HUMAN_ONLY = ("oauth", "wechat", "captcha_challenge", "session_expired_relogin")


def capabilities(region):
    if region == "cn":
        return CN_CAPABILITIES
    if region == "ov":
        return OV_CAPABILITIES
    raise ValueError("unknown region")


def host(region):
    value = HOSTS.get(region)
    if not value:
        raise ValueError("unknown region")
    return value


def automatic(region, action):
    """True only for a fixed, region-appropriate login action."""
    return action in AUTOMATIC_ACTIONS.get(region, ())


def identity_label(region):
    return "手机号" if region == "cn" else "邮箱"


def code_ttl(region):
    return capabilities(region)["codeTtlSeconds"]
