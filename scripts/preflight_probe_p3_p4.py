"""P3/P4 探针 preflight：在 Max 之外把「非 Max 依赖」的代码真跑一遍。

背景：连续两轮在 Max 里当编译器——
  1) `_stage("js_create_box", name=...)` 与形参 name 撞名
  2) 改签名时漏了函数体里的 print(name)，py_compile 抓不到（编译期合法，运行期 NameError）

本脚本用 AST 摘掉末尾的 main() 调用，exec 整个模块，然后直接演练辅助函数，
把这类问题在 5 秒内暴露，而不是让用户在 3ds Max 里试错。

用法：python scripts/preflight_probe_p3_p4.py
"""

from __future__ import annotations

import ast
import sys
import traceback
from pathlib import Path

TARGET = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else Path(__file__).with_name("probe_p3_p4.py")
)


def main() -> int:
    src = TARGET.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(TARGET))

    # 移除顶层 `main()` 调用（保留函数定义）
    kept = []
    for node in tree.body:
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "main"
        ):
            continue
        kept.append(node)
    tree.body = kept

    ns: dict = {"__name__": "preflight", "__file__": str(TARGET)}
    exec(compile(tree, str(TARGET), "exec"), ns)  # noqa: S102

    # preflight 演练不应污染真机状态文件（_flush 读的是模块级 STATUS）
    if "STATUS" in ns:
        import tempfile as _tempfile

        ns["STATUS"] = Path(_tempfile.gettempdir()) / "tripomaxai_preflight_status.json"

    checks: list[tuple[str, bool, str]] = []

    def check(label: str, fn):
        try:
            fn()
            checks.append((label, True, ""))
        except BaseException as exc:  # noqa: BLE001
            checks.append((label, False, "%s: %s" % (type(exc).__name__, exc)))
            traceback.print_exc()

    # 1) 曾经的事故点：业务参数叫 name，不应再和形参冲突
    check("_stage 接受 name= 业务参数", lambda: ns["_stage"]("unit_test", name="value", other=1))

    # 2) _stage 的 print 分支（改签名时漏改过）
    check("_stage print 分支", lambda: ns["_stage"]("unit_test_print"))

    # 3) _fail 正常工作
    check("_fail 记录异常", lambda: ns["_fail"]("unit_test_fail", ValueError("boom")))

    # 4) 页面模板关键钩子（握手 / 触发 / 上报）
    if "PAGE" in ns:
        page = ns["PAGE"]
        for token in ("fetch('/ready'", "window.startProbe", "ping();", "auroraview.api"):
            checks.append(
                ("PAGE 含 %r" % token, token in page, "模板缺少关键钩子")
            )

    # 5) 状态机字段可用
    check("状态可序列化", lambda: __import__("json").dumps(ns["_state"], ensure_ascii=False))

    ok = all(passed for _, passed, _ in checks)
    print("\n=== PREFLIGHT ===")
    for label, passed, detail in checks:
        suffix = (" -> " + detail) if (detail and not passed) else ""
        print(("  OK   " if passed else "  FAIL ") + label + suffix)
    print("\nresult:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
