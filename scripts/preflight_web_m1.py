"""Web UI 契约层预检（M1 → M3a；Max 外，无需 Qt / CDP / 登录 / 真实导出）。

在 M0 预检的基础上追加：
- 单测 59 项（protocol + studio_link + export）
- job 通道：慢动作立即返回 jobId，结果经 job.result 事件回推
- 付费面：``asset.export`` / ``asset.resume`` 进 paidActions，导出流程不得自动重试
- 导入守卫：``asset.import`` 必须同步、只认项目导出目录
- 资产归一化：分页、短 ID、旗标、hasMore

跑法：
  python -X utf8 scripts/preflight_web_m1.py
"""
from __future__ import annotations

import gzip
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

DIST = ROOT / "src" / "tripo_max_ai" / "ui" / "web" / "dist"
BUDGET_GZIP = 300 * 1024

results = []


def check(label: str, passed: bool, detail: str = "") -> None:
    results.append((label, passed, detail))


def gzip_total(folder: Path) -> int:
    return sum(len(gzip.compress(p.read_bytes(), 9)) for p in folder.rglob("*") if p.is_file())


class FakeService:
    def __init__(self):
        self.calls = []

    def list_assets(self, offset, size, asset_type, asset_filter):
        self.calls.append((offset, size, asset_type, asset_filter))
        return {
            "items": [
                {
                    "projectId": "abcdef123456",
                    "shortId": "abcdef12",
                    "name": "预检资产",
                    "isOwner": True,
                    "status": "success",
                    "type": "model",
                    "rigType": "",
                    "flags": {"rigged": True, "segmented": False, "textured": True, "smartMesh": False},
                }
            ],
            "offset": offset,
            "size": size,
            "total": 30,
            "hasMore": True,
            "maxAssets": 100,
            "source": "studio-session",
            "readOnly": True,
        }


def _code_only(path: Path) -> str:
    """去掉整行注释，避免把「历史修正说明」误判成现行实现。"""
    kept = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0]
        if line.strip():
            kept.append(line)
    return "\n".join(kept)


def run_arch_checks() -> None:
    """M2 真机事故的防回归断言（见 docs/UI-INTEGRATION.md §13.1）。"""
    web = ROOT / "src" / "tripo_max_ai" / "ui" / "web"
    commands_src = _code_only(web / "commands.py")
    link_src = _code_only(web / "studio_link.py")
    check(
        "数据层不在 Max 进程内直连 CDP",
        "studio_browser_transport" not in commands_src
        and "import websocket" not in commands_src,
        "commands.py 不得 import CDP 传输层（Max 内嵌 Python 无 websocket-client）",
    )
    check(
        "数据层走外部解释器 worker",
        "--oneshot" in link_src and "studio_worker.py" in link_src,
        "studio_link.WorkerBridge -> studio_worker.py --oneshot",
    )
    check(
        "区域按 CDP 实际页面判定",
        "detect_region" in link_src and "STUDIO_HOSTS" in link_src,
        "配置键会漂移，不能当判据",
    )

    # ---- M3a：付费与导入的防回归断言 ----
    export_src = _code_only(web / "asset_export.py")
    max_src = _code_only(web / "max_link.py")
    check(
        "导出只在一个地方提交（禁止轮询里自动重试）",
        export_src.count('"asset.export"') == 1,
        "asset_export.py 的 asset.export 字面量应只出现 1 次；出现多次意味着某个失败"
        "分支会重新提交，那就是二次计费",
    )
    check(
        "导入路径限定在受信根内",
        "allowed_roots" in max_src and "relative_to" in max_src,
        "max_link 不能退化成任意文件导入接口",
    )

    # ---- M3b：生成链路的防回归断言 ----
    gen_src = _code_only(web / "model_gen.py")
    check(
        "生成只在 model_gen.submit 里提交一次",
        gen_src.count('"text.submit"') == 1,
        "text.submit 字面量应只出现 1 次；多一处就意味着某个失败分支会重新提交，"
        "而生成是提交即计费",
    )
    check(
        "生成补参数错在 dispatch 阶段拦截",
        "def _validate_generate" in _code_only(web / "commands.py"),
        "慢动作晚几秒报参数错，用户会以为任务已提交",
    )
    check(
        "生成链路不直连 CDP（仍走外部 worker）",
        "websocket" not in gen_src and "build_opener" not in gen_src,
        "Max 内嵌解释器没有 websocket-client",
    )


def run_unit_tests() -> None:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for module in ("tests.test_web_protocol", "tests.test_web_studio_link",
                   "tests.test_web_export", "tests.test_web_auth",
                   "tests.test_web_generate"):
        suite.addTests(loader.loadTestsFromName(module))
    stream = open(__import__("os").devnull, "w")
    runner = unittest.TextTestRunner(stream=stream, verbosity=0)
    outcome = runner.run(suite)
    check(
        "契约/数据层/导出/登录/生成单测全过（protocol + studio_link + export + auth + generate）",
        outcome.wasSuccessful(),
        "%d 项，失败 %d，错误 %d"
        % (outcome.testsRun, len(outcome.failures), len(outcome.errors)),
    )


def main() -> int:
    # 先跑 M0 的既有检查，避免里程碑回退
    import preflight_web_m0  # noqa: PLC0415

    probe_results = preflight_web_m0.results
    m0_rc = preflight_web_m0.main()
    m0_total = len(probe_results)
    m0_failed = sum(1 for _, ok, _ in probe_results if not ok)
    check("M0 预检无回退", m0_rc == 0, "%d 项，失败 %d" % (m0_total, m0_failed))

    run_arch_checks()
    run_unit_tests()

    from tripo_max_ai.ui.web.commands import CommandRouter

    events = []
    service = FakeService()
    router = CommandRouter(
        service=service,
        region="cn",
        emit=lambda name, payload: events.append((name, payload)),
        runner=lambda task: task(),
    )

    caps = router.dispatch("app.capabilities", {}).get("data") or {}
    check("能力表含 assets.list", "assets.list" in caps.get("actions", []), ",".join(caps.get("actions", [])))
    # M3a 起付费面不再为空：导出会真实消耗额度，必须能被前端点名。
    # M3b 追加生成与生成后导出；排序是字典序，改注册表时这里会立刻报出来。
    check(
        "写操作已登记（导出/导入/接回/生成/生成导出）",
        caps.get("mutating") == [
            "asset.export", "asset.import", "asset.resume",
            "model.export", "model.generate",
        ],
        str(caps.get("mutating")),
    )
    check(
        "paidActions 只含会花钱的动作",
        (caps.get("features") or {}).get("paidActions") == [
            "asset.export", "asset.resume", "model.export", "model.generate",
        ],
        str((caps.get("features") or {}).get("paidActions")),
    )
    check(
        "生成链路声明完整",
        (caps.get("features") or {}).get("generation", {}).get("submitAction") == "model.generate",
        str((caps.get("features") or {}).get("generation")),
    )
    check("事件白名单已暴露", "job.result" in caps.get("events", []), ",".join(caps.get("events", [])))
    check("进度事件已登记", "job.progress" in caps.get("events", []), ",".join(caps.get("events", [])))
    version = str(caps.get("version", ""))
    check("版本号进入 M3", version.rsplit("-", 1)[-1].startswith("m3"), version)

    # ---- 提示词增强：官方免费 GET，绝不能被标成付费或写操作 ----
    # 误标 paid 会让前端弹二次确认、甚至把提示词当成付费提交；误标 mutating 会
    # 触发「写操作确认」。真机该服务返回 400/2005，前端保留原文，所以这个动作
    # 永远不该出现在任何付费/写面里。
    check(
        "prompt.enhance 已注册且免费只读",
        "prompt.enhance" in caps.get("actions", [])
        and "prompt.enhance" not in caps.get("mutating", [])
        and "prompt.enhance" not in (caps.get("features") or {}).get("paidActions", []),
        json.dumps({
            "mutating": caps.get("mutating"),
            "paidActions": (caps.get("features") or {}).get("paidActions"),
        }, ensure_ascii=False),
    )

    # ---- 分发守卫：依赖必须自带 ----
    # Max 内嵌 Python 不能 pip install，用户机器也不能假设装过 Python 包。
    # 原版 Bridge 把 websockets 整个塞进 lib/；我们把 websocket-client 放进
    # src/tripo_max_ai/vendor/ 并由 WorkerBridge 注入 PYTHONPATH。
    vendor = ROOT / "src" / "tripo_max_ai" / "vendor" / "websocket"
    check(
        "外部解释器的依赖随插件分发（vendor/websocket）",
        (vendor / "__init__.py").is_file() and (vendor / "LICENSE").is_file(),
        str(vendor),
    )

    # ---- M3c：面板内登录的防回归断言 ----
    # 登录是唯一会把用户输入送进官网页面的链路，四条边界都必须能被这里看到。
    login = (caps.get("features") or {}).get("login") or {}
    check(
        "登录动作全部注册",
        {"auth.state", "auth.begin", "auth.send_code", "auth.verify", "auth.reveal"}
        <= set(login.get("actions") or []),
        str(login.get("actions")),
    )
    check(
        "只有国内站开放自动代填且浏览器在后台",
        login.get("autoRegions") == ["cn"] and login.get("background") is True,
        json.dumps(login, ensure_ascii=False),
    )
    bad_phone = router.dispatch("auth.send_code", {"phone": "12345"})
    check(
        "手机号格式在 dispatch 阶段被拒（不许先占一个 job）",
        "jobId" not in bad_phone
        and (bad_phone.get("error") or {}).get("code") == "E_BAD_PAYLOAD",
        json.dumps(bad_phone, ensure_ascii=False),
    )

    # 导入必须在 dispatch 阶段同步执行完（pymxs 只能主线程），不能返回 jobId。
    sync_import = router.dispatch("asset.import", {"path": "not-ours.fbx"})
    check(
        "asset.import 同步执行且拒绝非导出目录路径",
        "jobId" not in sync_import
        and (sync_import.get("error") or {}).get("code") == "E_BAD_PAYLOAD",
        json.dumps(sync_import, ensure_ascii=False),
    )
    # 导出参数校验必须在 dispatch 阶段完成，不能排进 job 线程再报错。
    early = router.dispatch("asset.export", {})
    check(
        "导出参数在 dispatch 阶段同步校验",
        "jobId" not in early and (early.get("error") or {}).get("code") == "E_BAD_PAYLOAD",
        json.dumps(early, ensure_ascii=False),
    )

    envelope = router.dispatch("assets.list", {"offset": 0, "size": 12})
    check("assets.list 立即返回 jobId", bool(envelope.get("jobId")), json.dumps(envelope, ensure_ascii=False))
    pushed = dict(events)
    check("job.result 事件已发出", "job.result" in pushed, ",".join(dict(events).keys()))
    data = (pushed.get("job.result") or {}).get("data") or {}
    check("资产条数与分页字段齐备", len(data.get("items", [])) == 1 and data.get("hasMore") is True,
          json.dumps({k: data.get(k) for k in ("offset", "size", "total", "hasMore")}, ensure_ascii=False))
    check("短 ID 已计算", (data.get("items") or [{}])[0].get("shortId") == "abcdef12", "")

    bad = router.dispatch("assets.list", {"size": 99})
    check("越界 size 被拒", bad.get("ok") is True and "job.error" in dict(events),
          (dict(events).get("job.error") or {}).get("error", {}).get("code", ""))

    unknown = router.dispatch("assets.nope", {})
    check(
        "未知 action 仍是同步 E_BAD_ACTION",
        (unknown.get("error") or {}).get("code") == "E_BAD_ACTION",
        json.dumps(unknown.get("error"), ensure_ascii=False),
    )

    # ---- 前端接线护栏：源码改了但按钮没接上，构建产物会悄悄退回旧体验 ----
    # 这些是稳定的代码标识符（不是会随文案改动的中文字符串），钉住「action 调用 /
    # 禁用条件 / 一键撤销」与「官方筛选枚举 / 归属切换」是否还在源码里。
    web_src = ROOT / "web" / "src"
    gen_src = (web_src / "Generate.vue").read_text(encoding="utf-8")
    asset_src = (web_src / "AssetList.vue").read_text(encoding="utf-8")
    check(
        "生成页提示词增强接线完整（含撤销与失败不覆盖）",
        all(k in gen_src for k in (
            "'prompt.enhance'", "enhancePrompt", "canEnhance", "undoEnhance", "undoPrompt",
        )),
        "检查 Generate.vue 的 action / 禁用条件 / 撤销状态",
    )
    check(
        "资产页筛选 chips 与归属页签接线完整",
        all(k in asset_src for k in (
            "smart_mesh", "textured", "untextured", "rigged",
            "collected", "changeOwner", "assetFilter",
        )),
        "检查 AssetList.vue 的官方枚举与归属切换",
    )

    if (DIST / "index.html").is_file():
        size = gzip_total(DIST)
        check("dist gzip 总体积 <= 300KB", size <= BUDGET_GZIP, "%.1f KB" % (size / 1024))
        import prune_web_dist  # noqa: PLC0415

        stale = prune_web_dist.stale_files(DIST)
        check(
            "dist 无未引用的旧产物",
            not stale,
            "残留 %d 个：%s" % (len(stale), ", ".join(p.name for p in stale)),
        )
    else:
        check("dist/index.html 存在", False, str(DIST))

    failures = [r for r in results if not r[1]]
    for label, passed, detail in results:
        print(("  OK   " if passed else "  FAIL ") + label + ((" -> " + detail) if detail else ""))
    print("\nM1~M3b: %d/%d passed" % (len(results) - len(failures), len(results)))

    import json as _json
    import time as _time

    record = {
        "probe": "web_m1_m2_preflight",
        "label": "Web UI 契约层预检（M1 契约 → M2 只读资产 → M3a 导出导入）",
        "checkedAt": _time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "result": "pass" if not failures else "fail",
        "score": "%d/%d" % (len(results) - len(failures), len(results)),
        "checks": [
            {"label": label, "pass": passed, "detail": detail} for label, passed, detail in results
        ],
        "notes": (
            "全程 Max 外、零费用：没有提交任何真实导出。"
            "真机部分（真实资产导出、下载包解包、导入场景中的几何与材质）需用户在 Max 内验证，"
            "见 docs/UI-INTEGRATION.md M3a 段。"
        ),
    }
    out = ROOT / "verification" / "web-m1-m2-preflight.json"
    out.write_text(_json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print("证据 -> %s" % out)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
