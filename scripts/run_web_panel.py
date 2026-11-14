"""Max 内入口：创建 M0 Web 面板。

用法：3ds Max -> Scripting -> Run Script -> scripts/run_web_panel.ms
本文件由 python.ExecuteFile 执行，跑在 Max 自带 Python 3.10 里。
"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_DEPS_CANDIDATES = [
    os.environ.get("TRIPOMAX_DEPS", ""),
    str(Path(os.environ.get("LOCALAPPDATA", "")) / "TripoMaxAI" / "probe_deps"),
    str(ROOT / "vendor" / "py310"),
]

_panel = None


def _ensure_deps() -> str:
    for candidate in _DEPS_CANDIDATES:
        if candidate and Path(candidate).exists():
            if candidate not in sys.path:
                sys.path.insert(0, candidate)
            return candidate
    return ""


def _dump_failure(stage: str, exc: BaseException) -> None:
    """入口级失败也落状态文件——此前只 print 到 Listener，助手无法回读。"""
    import json
    import traceback as _tb

    target = Path(os.environ.get("LOCALAPPDATA", "")) / "TripoMaxAI" / "web-panel-status.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {
                "stage": stage,
                "ok": False,
                "at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
                "python": sys.version,
                "error": str(exc)[:500],
                "traceback": _tb.format_exc()[-1500:],
            },
            ensure_ascii=False,
            indent=2,
        )
        with io.open(str(target), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
    except BaseException:  # noqa: BLE001
        pass


def main() -> int:
    global _panel
    print("[TripoMaxAI][web] python=%s" % sys.version.split()[0])
    deps = _ensure_deps()
    print("[TripoMaxAI][web] deps=%s" % (deps or "<none>"))

    try:
        import auroraview
        import qtpy
    except BaseException as exc:  # noqa: BLE001
        print("[TripoMaxAI][web] 依赖导入失败: %s" % exc)
        _dump_failure("deps_import", exc)
        return 2

    print(
        "[TripoMaxAI][web] auroraview=%s binding=%s qt=%s"
        % (getattr(auroraview, "__version__", "?"), qtpy.API_NAME, qtpy.QT_VERSION)
    )

    try:
        import qtmax
        from qtpy import QtWidgets

        # Max 启动时 startup 已把站点副本 tripo_max_ai 载入 sys.modules（release 0.6.2，
        # 不含 M0 的 ui/web 子包），子包查找走父包 __path__ 指向站点 → 直接 import 必失败。
        # 把仓库路径追加进包 __path__，让 ui.web 从开发树加载，不动已加载的其余模块。
        import tripo_max_ai
        import tripo_max_ai.ui as _tripo_ui

        for _pkg, _extra in (
            (tripo_max_ai, SRC / "tripo_max_ai"),
            (_tripo_ui, SRC / "tripo_max_ai" / "ui"),
        ):
            _path_entry = str(_extra)
            if _path_entry not in _pkg.__path__:
                _pkg.__path__.append(_path_entry)
        print("[TripoMaxAI][web] tripo_max_ai <- %s" % getattr(tripo_max_ai, "__file__", "?"))

        from tripo_max_ai.ui.web import panel_web
        from tripo_max_ai.ui.web.panel_web import create_web_panel, status_path

        print("[TripoMaxAI][web] panel_web <- %s" % panel_web.__file__)

        parent = qtmax.GetQMaxMainWindow()
        if parent is None:
            print("[TripoMaxAI][web] GetQMaxMainWindow() 返回 None，请在交互式 Max 中运行")
            _dump_failure("no_qmax_main_window", RuntimeError("GetQMaxMainWindow() returned None"))
            return 3

        # ExecuteFile 每次都会重跑顶层赋值，模块级 _panel 守卫会被抹掉；
        # 按 objectName 找现有停靠面板，避免重复创建（第二个 WebView2 会撞 UDF）。
        for existing in parent.findChildren(QtWidgets.QDockWidget):
            if existing.objectName() == panel_web.OBJECT_NAME:
                existing.show()
                existing.raise_()
                _panel = existing
                print("[TripoMaxAI][web] 复用已存在的面板")
                return 0

        _panel = create_web_panel(parent)
        print("[TripoMaxAI][web] 面板已创建，状态文件: %s" % status_path())
        return 0
    except BaseException as exc:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        print("[TripoMaxAI][web] 创建面板失败: %s" % exc)
        _dump_failure("create_panel", exc)
        return 4


# python.ExecuteFile 执行文件时 __name__ 不一定是 "__main__"（真机实测守卫不触发，
# main() 根本不执行 → 无弹窗、无状态文件、无面板）。与 tools/acceptance_real_max.py
# 同型：顶层直接调用，两种执行方式都生效。
main()
