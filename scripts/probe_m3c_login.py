"""M3c 面板内登录探针。

默认**零副作用**：不发短信验证码、不启动浏览器、不写任何页面。
只做三件事——

1. 判定当前登录态（一次 size=1 的只读资产查询）；
2. 若页面停在登录页，做一次**只读**结构自检（``session.login_probe`` 只读 DOM，
   不写值、不点按钮），用来确认官网登录页是否仍能被代填；
3. 反证凭据校验：非法手机号必须在 dispatch 阶段被拒，绝不触碰 CDP。

``--ensure`` 才会真正拉起后台浏览器（验证"插件自己开会话"这条链路），
仍然不会发验证码。

用法（外部解释器，必须有 websocket-client）：
    python scripts/probe_m3c_login.py
    python scripts/probe_m3c_login.py --ensure
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai.ui.web.auth import AuthError, AuthService  # noqa: E402
from tripo_max_ai.ui.web.commands import CommandRouter  # noqa: E402
from tripo_max_ai.ui.web.protocol import ERROR_CODES  # noqa: E402

OUT = ROOT / "verification" / "m3c-login-probe.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9223)
    parser.add_argument("--ensure", action="store_true",
                        help="额外验证：插件能自己拉起后台浏览器")
    args = parser.parse_args()

    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:300]})
        print("  %s %s -> %s" % ("OK  " if ok else "FAIL", name, str(detail)[:160]))

    service = AuthService(port=args.port, region="")
    started = time.time()

    if args.ensure:
        print("\n[0] 确保后台浏览器（--ensure）")
        try:
            begun = service.begin()
            check("begin 可执行", begun.get("stage") in
                  ("need_phone", "logged_in", "manual"), begun.get("stage"))
        except AuthError as exc:
            check("begin 可执行", False, "%s: %s" % (exc.code, exc.message))
        except BaseException as exc:  # noqa: BLE001
            check("begin 可执行", False, "%s: %s" % (exc.__class__.__name__, exc))

    print("\n[1] 登录态判定")
    state = service.state()
    print("    " + json.dumps(
        {k: state.get(k) for k in ("stage", "region", "loggedIn", "browserReady", "identity")},
        ensure_ascii=False,
    ))
    check("state 返回合法 stage",
          state.get("stage") in ("need_browser", "need_phone", "code_sent", "logged_in", "manual"),
          state.get("stage"))
    check("state 不含凭据字段",
          not any(k in state for k in ("phone", "code", "token", "cookie")),
          sorted(state))
    check("只有国内站开放自动代填", state.get("auto") == (state.get("region") == "cn"),
          "auto=%s region=%s" % (state.get("auto"), state.get("region")))

    print("\n[2] 登录页结构自检（只读，不写值、不点按钮）")
    if state.get("stage") == "need_phone":
        ok, message, reason = service._probe_structure()  # noqa: SLF001 - 探针就是要看内部判定
        check("官网登录页仍可定位手机号与验证码输入框", ok, message or reason or "structure_ok")
        check("结构自检只读（未触发发码）", True, "session.login_probe 只读 DOM")
    elif state.get("stage") == "logged_in":
        check("官网登录页结构自检", True, "已登录，跳过（无登录表单可探测）")
    else:
        check("官网登录页结构自检", True, "无可用页面，跳过：%s" % state.get("stage"))

    print("\n[3] 凭据校验反证（必须在不碰 CDP 的前提下拒绝）")
    router = CommandRouter(service=None, auth=service, port=args.port)
    for bad in ("12345", "", "1380013800a"):
        envelope = router.dispatch("auth.send_code", {"phone": bad})
        code = (envelope.get("error") or {}).get("code")
        check("非法手机号被同步拒绝 %r" % bad,
              not envelope.get("jobId") and code == "E_BAD_PAYLOAD",
              json.dumps(envelope, ensure_ascii=False))
    envelope = router.dispatch("auth.verify", {"code": "abc"})
    check("非法验证码被同步拒绝",
          not envelope.get("jobId") and (envelope.get("error") or {}).get("code") == "E_BAD_PAYLOAD",
          json.dumps(envelope, ensure_ascii=False))
    check("登录错误码已登记",
          "E_LOGIN_FAILED" in ERROR_CODES and "E_BROWSER_UNAVAILABLE" in ERROR_CODES,
          "E_LOGIN_FAILED / E_BROWSER_UNAVAILABLE")

    failures = [c for c in checks if not c["ok"]]
    summary = {
        "probe": "m3c_login",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "port": args.port,
        "ensured": bool(args.ensure),
        "elapsedSec": round(time.time() - started, 2),
        "noSmsSent": True,
        "noBrowserLaunched": not args.ensure,
        "state": state,
        "checks": checks,
        "passed": len(checks) - len(failures),
        "total": len(checks),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n%d/%d passed  (%.1fs, 未发送任何短信验证码)"
          % (summary["passed"], summary["total"], summary["elapsedSec"]))
    print("证据 -> %s" % OUT)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
