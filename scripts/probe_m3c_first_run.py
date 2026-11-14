"""M3c 首次使用探针：模拟"刚装插件、本机没有任何 Studio 会话"的用户。

用**独立端口（9333）+ 独立 profile** 跑，完全不碰用户正在用的 9223 会话；
结束时只关掉自己启动的那一个浏览器。

零费用、零短信，验证三件事：

1. 什么都没有时，``auth.state`` 判定 need_browser，且**不启动任何进程**；
2. ``auth.begin`` 能自己拉起**隐藏**的 Edge 并打开工作台；
3. 未登录状态下 ``session.login_probe`` 能**只读**定位手机号与验证码输入框
   —— 这条决定"插件内登录"到底能不能代填。结构不符会如实报 dom_changed，
   那是必须知道的坏消息，不能被跳过。

用法（外部解释器）：
    python scripts/probe_m3c_first_run.py [--port 9333] [--keep]
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai.ui.web.auth import AuthError, AuthService  # noqa: E402
from tripo_max_ai.ui.web.studio_link import studio_pages  # noqa: E402

OUT = ROOT / "verification" / "m3c-first-run.json"

# 只读页面快照：不改值、不点按钮、不发请求。用来回答"代填为什么找不到表单"——
# 是页面还在渲染，还是根本停在了没有登录框的落地页/活动页。
PAGE_SNAPSHOT_JS = r"""(() => ({
  href: location.href,
  title: document.title,
  readyState: document.readyState,
  inputCount: document.querySelectorAll('input').length,
  buttons: Array.from(document.querySelectorAll('button'))
    .map(b => (b.innerText || '').trim().replace(/\s+/g, ' ')).filter(Boolean).slice(0, 20),
  bodyText: (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, 500),
  hasLoginWord: /登录|Log ?in|Sign ?in/i.test(document.body.innerText || '')
}))()"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=9333)
    parser.add_argument("--keep", action="store_true", help="保留浏览器（默认跑完关掉）")
    args = parser.parse_args()

    data_root = Path(tempfile.gettempdir()) / ("TripoMaxAI-m3c-first-run-%d" % args.port)
    data_root.mkdir(parents=True, exist_ok=True)
    checks = []
    started = time.time()

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)[:400]})
        print("  %s %s -> %s" % ("OK  " if ok else "FAIL", name, str(detail)[:180]))

    service = AuthService(port=args.port, region="", data_root=data_root)

    print("\n[1] 空环境：不该启动任何进程")
    before = len(studio_pages(args.port))
    state = service.state()
    after = len(studio_pages(args.port))
    check("无会话时判定 need_browser", state.get("stage") == "need_browser",
          "%s (pages %d→%d)" % (state.get("stage"), before, after))
    check("auth.state 不启动浏览器", before == after == 0, "pages=%d" % after)

    print("\n[2] auth.begin 自己拉起隐藏窗口")
    stage_after = ""
    try:
        begun = service.begin()
        stage_after = str(begun.get("stage") or "")
        check("begin 不报错", True, stage_after)
        check(
            "拉起后进入待登录状态（插件自己点开了登录框）",
            stage_after == "need_phone",
            "%s %s" % (stage_after, begun.get("message") or ""),
        )
        check("全流程未弹出可见窗口", not begun.get("revealed"),
              "revealed=%s" % begun.get("revealed"))
    except AuthError as exc:
        check("begin 不报错", False, "%s: %s" % (exc.code, exc.message))
    except BaseException as exc:  # noqa: BLE001
        check("begin 不报错", False, "%s: %s" % (exc.__class__.__name__, exc))

    print("\n[3] 登录页结构自检（只读：不写值、不点按钮、不发码）")
    pages = studio_pages(args.port)
    for page in pages:
        print("    页面: %s" % page.get("url"))
    raw = {"ok": False, "error": "no_page"}
    try:
        raw = service._call("session.login_probe")  # noqa: SLF001
    except BaseException as exc:  # noqa: BLE001
        raw = {"exception": "%s: %s" % (exc.__class__.__name__, exc)}
    print("    probe: " + json.dumps(raw, ensure_ascii=False)[:400])
    check("官网登录页可定位手机号与验证码输入框", bool(raw.get("ok")),
          json.dumps(raw, ensure_ascii=False)[:300])
    if not raw.get("ok"):
        # 未登录时页面若停在工作台、没有弹出登录框，代填就无从下手。
        # 这必须作为独立结论报出来，不能被"已转人工"掩盖。
        check("失败原因是可诊断的（有 error/reason）",
              bool(raw.get("error") or raw.get("reason") or raw.get("exception")),
              raw.get("reason") or raw.get("error") or raw.get("exception") or "")

    print("\n[3.5] 页面实况（只读：回答为什么找不到表单）")
    snapshot = {}
    try:
        from tripo_max_ai.studio_browser_transport import StudioBrowserTransport

        snapshot = StudioBrowserTransport(args.port)._evaluate(  # noqa: SLF001
            PAGE_SNAPSHOT_JS, host="studio.tripo3d.com"
        )
    except BaseException as exc:  # noqa: BLE001
        snapshot = {"exception": "%s: %s" % (exc.__class__.__name__, exc)}
    print("    " + json.dumps(snapshot, ensure_ascii=False)[:600])
    check("页面可读且拿到了文本", bool(snapshot.get("bodyText") or snapshot.get("title")),
          snapshot.get("href") or snapshot.get("exception") or "")

    print("\n[3.6] 点开「注册/登录」后能否代填（走正式 action）")
    opened = {}
    reopened = {}
    try:
        opened = service._call("session.login_open")  # noqa: SLF001
        print("    open: " + json.dumps(opened, ensure_ascii=False)[:300])
        if opened.get("ok"):
            reopened = service._call("session.login_probe")  # noqa: SLF001
            print("    复检: " + json.dumps(reopened, ensure_ascii=False)[:300])
        check("点开后出现可代填的手机号/验证码输入框", bool(reopened.get("ok")),
              json.dumps(reopened or opened, ensure_ascii=False)[:300])
    except BaseException as exc:  # noqa: BLE001
        check("点开后出现可代填的手机号/验证码输入框", False,
              "%s: %s" % (exc.__class__.__name__, exc))

    if not args.keep:
        print("\n[4] 收尾：关闭本探针启动的浏览器")
        try:
            from tripo_max_ai.studio_session_bootstrap import close_studio_session

            closed = close_studio_session(data_root)
            check("只关自己启动的实例", True, json.dumps(closed, ensure_ascii=False)[:200])
        except BaseException as exc:  # noqa: BLE001
            check("只关自己启动的实例", False, "%s: %s" % (exc.__class__.__name__, exc))

    failures = [c for c in checks if not c["ok"]]
    summary = {
        "probe": "m3c_first_run",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "port": args.port,
        "dataRoot": str(data_root),
        "elapsedSec": round(time.time() - started, 1),
        "noSmsSent": True,
        "initialState": state,
        "stageAfterBegin": stage_after,
        "probeReply": raw,
        "pageSnapshot": snapshot,
        "openLogin": opened,
        "probeAfterOpen": reopened,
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
