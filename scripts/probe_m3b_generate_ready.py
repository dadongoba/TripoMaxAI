"""M3b 生成链路就绪探针 —— **零费用**：不提交任何生成任务。

能证明什么、不能证明什么要分清楚：

* 能证明：动作已注册、付费护栏就位、参数在 dispatch 阶段就被拦截、
  任务记录可读、``model.status`` 能真的问到 Studio、错误能折成契约错误。
* 不能证明：真实生成一次到底能不能跑通（那必然计费）。所以提交动作在这里
  只做「不调用」的断言，真机生成留给用户自己点一次。

用法：``python -X utf8 scripts/probe_m3b_generate_ready.py [--port 9223]``
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# 环境里的 *_proxy 会把 127.0.0.1 的 CDP 请求也代理掉，表现为「CDP 挂了」的假阴性。
for key in list(os.environ):
    if key.lower().endswith("_proxy"):
        os.environ.pop(key, None)

from tripo_max_ai.ui.web import model_gen  # noqa: E402
from tripo_max_ai.ui.web.commands import CommandRouter  # noqa: E402
from tripo_max_ai.ui.web.studio_link import WorkerBridge  # noqa: E402

OUT = ROOT / "verification" / "m3b-generate-ready.json"
results = []
submitted = []


def check(name, ok, detail=""):
    results.append({"name": name, "passed": bool(ok), "detail": str(detail)[:400]})
    print(("  [OK] " if ok else "  [!!] ") + name + (" — " + str(detail)[:200] if detail else ""))
    return ok


class NoCallService:
    """一旦被调用就证明「校验没在 dispatch 阶段拦住」。"""

    def channel(self):
        submitted.append("channel")
        raise AssertionError("参数非法时不得触达数据层")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9223)
    args = parser.parse_args()

    print("[1] 动作注册与付费护栏")
    router = CommandRouter(service=NoCallService())
    caps = router.dispatch("app.capabilities", {}).get("data") or {}
    version = str(caps.get("version") or "")
    check("版本号进入 M3b", version.endswith("-m3b"), version)
    paid = caps.get("features", {}).get("paidActions") or []
    check("生成与导出都在付费清单里", {"model.generate", "model.export"} <= set(paid), paid)
    generation = caps.get("features", {}).get("generation") or {}
    check("能力表声明了生成链路", generation.get("submitAction") == "model.generate",
          json.dumps(generation, ensure_ascii=False)[:200])
    check("声明任务可持久化（关面板不丢）", generation.get("durableJobs") is True, "")

    print("\n[2] 参数错必须在 dispatch 阶段被拦下（不碰数据层、不提交）")
    for label, payload in (
        ("空提示词", {"prompt": "   "}),
        ("未知字段", {"prompt": "椅子", "force": True}),
        ("面数类型错", {"prompt": "椅子", "faceLimit": "30000"}),
        ("未知版本", {"prompt": "椅子", "modelVersion": "v9"}),
        ("P1 配四边面", {"prompt": "椅子", "modelVersion": "Nexus-v1.0-20260214", "quad": True}),
    ):
        reply = router.dispatch("model.generate", payload)
        code = (reply.get("error") or {}).get("code")
        check("%s -> E_BAD_PAYLOAD" % label, code == "E_BAD_PAYLOAD", code or json.dumps(reply)[:120])
    check("非法参数一次都没触达数据层", not submitted, submitted)

    print("\n[3] 本地任务 ID 校验（防止拿路径穿越串去读盘）")
    for bad in ("", "z" * 32, "../studio_tasks/x", "b" * 31):
        reply = router.dispatch("model.status", {"localJobId": bad})
        code = (reply.get("error") or {}).get("code")
        check("拒绝 %r" % (bad[:12] or "<空>"), code == "E_BAD_PAYLOAD", code)

    bridge = WorkerBridge(port=args.port, region="")
    real_jobs = []
    try:
        print("\n[4] 读真实任务记录（只读）")
        real_jobs = model_gen.list_jobs(bridge, 20)
        check("text.jobs 可读", isinstance(real_jobs, list), "%d 条" % len(real_jobs))
        if real_jobs:
            sample = real_jobs[0]
            check("任务摘要形状正确", "localJobId" in sample and "stage" in sample,
                  "stage=%s kind=%s" % (sample.get("stage"), sample.get("kind")))
            check("任务带 prompt 字段（列表能认人）", "prompt" in sample,
                  repr(sample.get("prompt"))[:60])
        else:
            check("任务摘要形状正确", False, "还没有任何本地任务记录")

        print("\n[5] 用真实任务验证 model.status（只查状态，不提交）")
        if real_jobs:
            job_id = real_jobs[0]["localJobId"]
            detail = model_gen.status(bridge, job_id)
            check("model.status 返回可渲染摘要", bool(detail.get("localJobId")),
                  "stage=%s percent=%s" % (detail.get("stage"), detail.get("percent")))
        else:
            check("model.status 返回可渲染摘要", False, "缺少可查询的任务")

        print("\n[6] 不存在的任务 ID 要给明确原因，不能崩")
        try:
            model_gen.status(bridge, "f" * 32)
            check("未知任务被拒绝", False, "居然成功了")
        except model_gen.GenerateError as exc:
            check("未知任务被拒绝", exc.code == "E_BAD_PAYLOAD", "%s: %s" % (exc.code, exc))

        print("\n[7] 零费用证明：本探针没有创建任何任务")
        after = model_gen.list_jobs(bridge, 100)
        check("任务数量未增加", len(after) == len(real_jobs),
              "before=%d after=%d" % (len(real_jobs), len(after)))
    except BaseException as exc:  # noqa: BLE001
        check("数据层可用", False, "%s: %s" % (type(exc).__name__, str(exc)[:200]))

    passed = sum(1 for item in results if item["passed"])
    payload = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "port": args.port,
        "submittedGeneration": False,
        "checks": results,
        "passed": passed,
        "total": len(results),
        "realJobs": [
            {"localJobId": job["localJobId"], "kind": job["kind"], "stage": job["stage"]}
            for job in real_jobs[:5]
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nM3b 就绪探针: %d/%d passed -> %s" % (passed, len(results), OUT))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
