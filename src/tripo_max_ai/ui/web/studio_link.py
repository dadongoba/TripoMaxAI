"""把 Studio 只读命令交给外部解释器执行。

**为什么不在本进程直连 CDP**：``StudioBrowserTransport._evaluate`` 依赖
``websocket-client``，而 3ds Max 内嵌 Python 3.10 的 site-packages 只有
PySide2 / pymxs / qtmax，项目既有模块也明确写着「不要在 Max 中安装或混用依赖」。
所以数据层固定在外部解释器的 ``studio_worker.py`` 里跑，本模块只负责
「探测区域 → 拼一行命令 → 收一行结果」。

**与常驻 worker 的关系**：复用同一个 ``dispatch`` 表（``--oneshot`` 模式，
读一行写一行），因此两边的 action 语义不会漂移；一次性进程也不碰用户在
Studio 模式里已经开着的后台会话（CDP 允许多连接，60630 Bridge 不在本路径上）。
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

from ...studio_browser_transport import STUDIO_HOSTS

WORKER = Path(__file__).resolve().parents[2] / "studio_worker.py"
SRC_ROOT = WORKER.parent.parent
# 随插件分发的纯 Python 依赖（websocket-client）。外部解释器可能什么都没装，
# 不能假设用户机器上有 websocket-client —— 这是原版 Bridge 把 websockets
# 整个塞进 lib/ 的原因。这里以顶层包形式注入，见 vendor/README.md。
VENDOR_ROOT = WORKER.parent / "vendor"
DEFAULT_TIMEOUT = 60.0

# 测试可注入的 runner：fn(cmd, text, env, timeout) -> (returncode, stdout, stderr)
Runner = Callable[[List[str], str, Dict[str, str], float], Tuple[int, str, str]]


class StudioLinkError(Exception):
    """数据层不可用。commands 层会折成 E_STUDIO_UNAVAILABLE。"""

    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


# ---- CDP 探测（纯标准库，Max 内可直接跑） --------------------------


def _get_json(port: int, path: str, timeout: float = 3.0) -> Any:
    # 必须绕开系统代理：带 *_proxy 的环境里 urlopen("127.0.0.1") 会返回 502 或超时，
    # 表现为「CDP 挂了」的假阴性。
    opener = build_opener(ProxyHandler({}))
    with opener.open("http://127.0.0.1:%d%s" % (int(port), path), timeout=timeout) as resp:
        return json.load(resp)


def studio_pages(port: int = 9223, timeout: float = 3.0) -> List[Dict[str, str]]:
    """列出 CDP 上属于已知 Studio 域名的页面。连接失败返回空表。"""
    try:
        targets = _get_json(port, "/json/list", timeout)
    except BaseException:
        return []
    if not isinstance(targets, list):
        return []
    pages: List[Dict[str, str]] = []
    for item in targets:
        if not isinstance(item, dict) or item.get("type") != "page":
            continue
        url = str(item.get("url") or "")
        pages.append({"host": urlsplit(url).hostname or "", "url": url})
    return pages


def detect_region(port: int = 9223, timeout: float = 3.0) -> Optional[str]:
    """按 CDP 上实际打开的页面判定区域。

    配置键有 ``studioRegion``（界面选择）与 ``studioSessionRegion``（会话）两份，
    实测会不一致（界面 ov、会话 cn、实际开的是 cn 页面）。**页面是唯一可靠信号**，
    所以运行时以这里为准，让偏好设置退化成提示而不是判据。
    """
    counts: Dict[str, int] = {}
    for page in studio_pages(port, timeout):
        for region, host in STUDIO_HOSTS.items():
            if page["host"] == host:
                counts[region] = counts.get(region, 0) + 1
    if not counts:
        return None
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0] != "cn"))[0][0]


def resolve_data_root() -> Path:
    """定位 worker 的本地任务目录（导出/下载的任务记录都在这里）。

    **必须与原生面板用同一个目录**：``StudioTextWorkflow`` 把 export / download 的
    进度写成 ``<root>/studio_tasks/cn/<job_id>.json``，换目录就等于丢任务——
    ``asset.export`` 建的记录，下一次 ``asset.download`` 就查不到。
    默认值与 ``bootstrap.get_panel`` 保持一致（``<repo>/runtime``）。
    """
    override = os.environ.get("TRIPOMAXAI_DATA_ROOT", "").strip()
    if override:
        return Path(override)
    try:
        from qtpy import QtCore

        settings = QtCore.QSettings("TripoMaxAI", "Workspace")
        for key in ("dataRoot", "data_root"):
            value = settings.value(key, "")
            if value and Path(str(value)).exists():
                return Path(str(value))
    except BaseException:
        pass
    return WORKER.parents[2] / "runtime"


def resolve_external_python() -> str:
    """找到能跑 worker 的解释器（必须有 websocket-client）。

    Max 内 ``sys.executable`` 是 3dsmax.exe，绝不能用它。
    """
    override = os.environ.get("TRIPOMAXAI_STUDIO_PYTHON", "").strip()
    if override and Path(override).is_file():
        return override
    try:  # 用户在 Studio 模式里配过的解释器优先
        from qtpy import QtCore

        value = QtCore.QSettings("TripoMaxAI", "Workspace").value("studioSessionPython", "")
        if value and Path(str(value)).is_file():
            return str(value)
    except BaseException:
        pass
    try:
        from ..studio_session import find_external_python

        found = find_external_python()
        if found:
            return found
    except BaseException:
        pass
    return ""


# ---- 子进程桥 ------------------------------------------------------


def _subprocess_runner(cmd: List[str], text: str, env: Dict[str, str],
                       timeout: float) -> Tuple[int, str, str]:
    kwargs: Dict[str, Any] = {}
    if os.name == "nt":
        # 不弹控制台黑窗：面板里每翻一页都闪一下就没法用了。
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    try:
        proc = subprocess.run(
            cmd,
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            **kwargs,
        )
    except subprocess.TimeoutExpired:
        raise StudioLinkError("Studio 命令超时（%.0fs）" % timeout) from None
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _last_json(stdout: str) -> Optional[Dict[str, Any]]:
    for line in reversed([x for x in stdout.splitlines() if x.strip()]):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


class WorkerBridge:
    """一次性子进程调用 worker，形状与 ``StudioChannel`` 保持一致（``call``）。"""

    def __init__(
        self,
        port: int = 9223,
        region: str = "",
        python: str = "",
        timeout: float = DEFAULT_TIMEOUT,
        runner: Optional[Runner] = None,
        data_root: Optional[Path] = None,
    ) -> None:
        self.port = int(port)
        self.region = region if region in STUDIO_HOSTS else ""
        # region 为空 => auto：每次调用都重新探测，用户切换站点后不必重启面板。
        self._auto = not self.region
        self.timeout = float(timeout)
        self._python = str(python or "")
        self._data_root = Path(data_root) if data_root else None
        self._runner: Runner = runner or _subprocess_runner
        self.last_command: List[str] = []
        self.last_region = ""

    # -- 环境 ------------------------------------------------------

    def data_root(self) -> Path:
        if self._data_root is None:
            self._data_root = resolve_data_root()
        return self._data_root

    def interpreter(self) -> str:
        if not self._python:
            self._python = resolve_external_python()
        if not self._python:
            raise StudioLinkError(
                "找不到外部 Python 解释器：请在 Studio 模式里指定（需要 websocket-client）",
                retryable=False,
            )
        return self._python

    def resolve_region(self) -> str:
        if not self._auto and self.region:
            return self.region
        detected = detect_region(self.port)
        if detected:
            return detected
        raise StudioLinkError(
            "本机 %d 端口上没有 Studio 工作页：先在 Studio 模式打开官网工作页"
            % self.port
        )

    def describe(self) -> Dict[str, Any]:
        return {
            "kind": "external-worker",
            "python": self._python or "<auto>",
            "port": self.port,
            "region": self.region or "<auto>",
        }

    # -- 调用 ------------------------------------------------------

    def call(
        self,
        action: str,
        payload: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """执行一条 worker 命令。

        ``timeout`` 允许单个慢动作放宽窗口（如下载：worker 内部 CDN 下载
        90s×3 次重试，最坏 4 分钟多，塞不进默认 60s 的子进程窗口）。
        ``None`` 表示沿用实例默认值——普通命令保持快速失败。
        """
        region = self.resolve_region()
        self.last_region = region
        python = self.interpreter()
        cmd = [
            python, "-X", "utf8", str(WORKER),
            "--port", str(self.port),
            "--oneshot",
            # 不带 data_root 时 oneshot 拿不到 workflow，asset.export/download 会直接
            # 判「流程不可用」。带上才能让导出任务记录跨进程可见。
            "--data-root", str(self.data_root()),
        ]
        self.last_command = cmd
        line = json.dumps(
            {"id": 1, "action": action, "region": region, "payload": dict(payload or {})},
            ensure_ascii=True,
        )
        env = dict(os.environ)
        previous = env.get("PYTHONPATH", "")
        parts = [str(SRC_ROOT)]
        if VENDOR_ROOT.is_dir():
            parts.append(str(VENDOR_ROOT))
        if previous:
            parts.append(previous)
        env["PYTHONPATH"] = os.pathsep.join(parts)
        env["PYTHONIOENCODING"] = "utf-8"
        code, stdout, stderr = self._runner(
            cmd, line + "\n", env, self.timeout if timeout is None else float(timeout)
        )
        reply = _last_json(stdout)
        if reply is None:
            tail = (stderr or stdout or "").strip().splitlines()
            detail = tail[-1][:300] if tail else "无输出"
            raise StudioLinkError(
                "外部 Python 未能执行 Studio 命令（退出码 %s）：%s" % (code, detail),
                retryable=False,
            )
        return reply
