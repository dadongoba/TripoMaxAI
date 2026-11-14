"""M3a 通路就绪探针：零费用验证「导出链路已经接上」，不提交任何真实导出。

**为什么这样测**：``asset.export`` 会在 Studio 创建真实导出任务（可能计费），
所以探针绝不调用它。改用一条**不存在的 job_id** 去打 ``asset.query``：

- 修复前：oneshot 分支里 ``workflow=None``，dispatch 直接判「国内 Studio 资产流程不可用」
  → ``error=invalid_command``，message 含「流程不可用」；
- 修复后：workflow 已就位，请求进到 ``StudioTextWorkflow._get``，被 ID 格式校验拦下
  → message 含「任务 ID 无效」。

两者的 error 字段相同，**必须看 message 才能区分**。这就是本探针的核心断言。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

for _key in list(os.environ):
    if "proxy" in _key.lower():
        os.environ.pop(_key, None)

from tripo_max_ai.ui.web import asset_export, max_link  # noqa: E402
from tripo_max_ai.ui.web.commands import CommandRouter  # noqa: E402
from tripo_max_ai.ui.web.studio_link import (  # noqa: E402
    WorkerBridge,
    detect_region,
    resolve_data_root,
    resolve_external_python,
    studio_pages,
)

OUT = Path(os.environ.get("LOCALAPPDATA", "")) / "TripoMaxAI" / "m3a-export-ready.json"
results = []
report = {"steps": results, "expensiveActionsTriggered": False}


def step(label, passed, **extra):
    results.append({"step": label, "passed": bool(passed), **extra})
    print(("  OK   " if passed else "  FAIL ") + label + (
        (" -> " + json.dumps(extra, ensure_ascii=False)) if extra else ""
    ))


def main():
    # 1. 契约：导出必须被标记为付费动作
    router = CommandRouter()
    caps = router.dispatch("app.capabilities", {}).get("data") or {}
    paid = (caps.get("features") or {}).get("paidActions") or []
    step("asset.export 被标记为付费动作", "asset.export" in paid, paidActions=paid)
    step(
        "asset.import 不是付费动作（本地操作）",
        "asset.import" not in paid and "asset.import" in (caps.get("actions") or []),
    )

    # 2. 数据层环境
    pages = studio_pages(9223)
    step("CDP 可见 Studio 页面", bool(pages), count=len(pages),
         url=(pages[0]["url"][:80] if pages else ""))
    region = detect_region(9223)
    step("按页面判定区域", bool(region), region=region or "")

    python = resolve_external_python()
    step("找到外部解释器", bool(python), python=python or "")
    data_root = resolve_data_root()

    # 不存在的 job 打 asset.query：这是零费用区分「workflow 在不在」的唯一办法。
    bridge = WorkerBridge(port=9223, region=region or "", python=python,
                          data_root=data_root, timeout=90)
    try:
        reply = bridge.call("asset.query", {"job_id": "deadbeef" * 4})
    except BaseException as exc:  # noqa: BLE001
        step("asset.query 返回结构化回复", False, error=str(exc)[:200])
        return finish()

    message = str(reply.get("message") or "")
    # workflow 构造时会自建 <root>/studio_tasks/cn，所以目录检查放在调用之后。
    step("data_root 已可用", data_root.is_dir(), path=str(data_root))
    step(
        "oneshot 已加载 workflow（任务记录可查）",
        "任务不存在" in message,
        error=reply.get("error"), message=message[:120],
    )
    step(
        "不是「流程不可用」的旧症状",
        "流程不可用" not in message,
        message=message[:120],
    )
    step(
        "命令确实带上了 --data-root",
        "--data-root" in bridge.last_command,
        dataRoot=str(data_root),
    )

    # 4. 导入侧：路径白名单默认只认项目导出目录
    roots = [str(p) for p in max_link.allowed_roots()]
    step("导入白名单已限定到导出目录", bool(roots) and all("studio_tasks" in r or "TRIPOMAX" not in r for r in roots),
         roots=roots)
    try:
        max_link.import_model(str(Path(os.environ.get("TEMP", ".")) / "not-ours.fbx"))
        step("拒绝项目外路径", False, detail="居然通过了")
    except max_link.MaxImportError as exc:
        step("拒绝项目外路径", exc.code == "E_BAD_PAYLOAD", code=exc.code)

    # 5. 进度事件形状
    from tripo_max_ai.ui.web.protocol import EVENT_NAMES
    step("job.progress 已登记", "job.progress" in EVENT_NAMES)
    step(
        "超时错误会带 studioJobId 供接回",
        hasattr(asset_export.ExportError("E_TIMEOUT", "x"), "studio_job"),
    )
    return finish()


def finish() -> int:
    failures = [r for r in results if not r["passed"]]
    report["summary"] = {
        "total": len(results),
        "passed": len(results) - len(failures),
        "failed": len(failures),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nM3a: %d/%d passed (零费用，未提交任何导出)"
          % (len(results) - len(failures), len(results)))
    print("evidence -> %s" % OUT)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
