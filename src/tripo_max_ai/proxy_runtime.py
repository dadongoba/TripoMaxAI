# -*- coding: utf-8 -*-
"""TripoProxy - 进程内自启的本地代理运行时。零第三方依赖，仅标准库。

机制（详见 README.md）：
  1. 订阅按 User-Agent 分流；带 clash-verge UA 可直接得到完整 Clash YAML。
  2. 只保留订阅的 proxies 原文，丢弃自带 rules / dns / proxy-groups。
  3. 香港优先的 fallback 组，探测 Tripo CDN，不写 expected-status（默认 *）。
  4. 随机本地端口 + 随机入站鉴权 + skip-auth-prefixes: []，
     凭据只留在本进程内存，其它进程连不上这个端口。
  5. 不改系统代理 / 注册表；通过进程级环境变量注入，业务代码零改动。
  6. 退出时恢复环境与 opener、终止内核子进程、删除临时目录。

订阅链接等同于 bearer token：只从环境变量或调用参数读取，绝不写入源码。
"""
from __future__ import annotations

import argparse
import atexit
import base64
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

SUBSCRIPTION_UA = "clash-verge/v2.6.0"
# 健康检查必须选一个节点确实能收到 HTTP 响应的地址：cdn.tripo3d.ai 实测
# 在多个出口节点上 TLS 握手直接断开，会让 fallback 组把所有节点误判为失败。
# www.tripo3d.ai 在同一批节点上稳定返回 200，只用于探活，不携带任何凭据。
DEFAULT_HEALTH_URL = "https://www.tripo3d.ai/"
GROUP_NAME = "Tripo-Route"

ENV_SUBSCRIPTION = "TRIPOMAXAI_SUBSCRIPTION_URL"
ENV_CORE = "TRIPOMAXAI_MIHOMO"
ENV_OFF = "TRIPOMAXAI_PROXY_OFF"

AD_RE = re.compile(
    r"剩余流量|套餐到期|最新官网|发送邮件|注意[:：]|公告|官网|到期|流量|"
    r"节点超时|同步系统时间|客服|订阅地址|Telegram|使用说明", re.I
)
REGIONS = (
    ("hk", re.compile(r"香港|🇭🇰|\bHK\b|Hong\s?Kong|HKG", re.I)),
    ("jp", re.compile(r"日本|🇯🇵|\bJP\b|Japan|东京|Tokyo", re.I)),
    ("sg", re.compile(r"新加坡|🇸🇬|\bSG\b|Singapore|狮城", re.I)),
    ("us", re.compile(r"美国|🇺🇸|\bUS\b|United|洛杉矶|硅谷", re.I)),
    ("kr", re.compile(r"韩国|🇰🇷|\bKR\b|Korea", re.I)),
)
ENV_KEYS = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
            "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")

# 离线自检用的虚构订阅片段（无任何真实节点或凭证）。
SAMPLE_YAML = """proxies:
  - {name: "剩余流量：88.06 GB", type: trojan, server: ad.example.invalid, port: 443}
  - {name: "套餐到期", type: trojan, server: ad.example.invalid, port: 443}
  - {name: "🇭🇰香港-01 T 1.0x", type: ss, server: hk1.example.invalid, port: 443, cipher: aes-128-gcm, password: x}
  - {name: "🇭🇰香港-02 S 1.0x", type: trojan, server: hk2.example.invalid, port: 443, password: x, sni: x.example.invalid}
  - {name: "🇯🇵日本-01 1.0x", type: ss, server: jp1.example.invalid, port: 443, cipher: aes-128-gcm, password: x}
  - {name: "🇸🇬新加坡-01 1.0x", type: ss, server: sg1.example.invalid, port: 443, cipher: aes-128-gcm, password: x}
  - {name: "🇺🇸美国-01 1.0x", type: ss, server: us1.example.invalid, port: 443, cipher: aes-128-gcm, password: x}
proxy-groups:
  - name: 自动选择
    type: url-test
rules:
  - MATCH,DIRECT
"""


class ProxyError(RuntimeError):
    pass


# --------------------------------------------------------------------------- 订阅

def fetch_subscription(url, timeout=25, ua=SUBSCRIPTION_UA):
    """拉取订阅。此时代理尚未启动，走宿主原有网络；失败再试一次直连。"""
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read(4 * 1024 * 1024).decode("utf-8-sig", "replace")
    except Exception as first:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=timeout) as resp:
                text = resp.read(4 * 1024 * 1024).decode("utf-8-sig", "replace")
        except Exception:
            raise ProxyError("订阅下载失败：%s" % first) from None
    if not re.search(r"^proxies\s*:", text, re.M):
        raise ProxyError("订阅未返回 Clash YAML；检查链接是否有效、UA 是否被改写")
    return text


def _node_name(line):
    match = re.search(
        r"\bname\s*:\s*(?:\"((?:[^\"\\]|\\.)*)\"|'([^']*)'|([^,}\n]+))", line
    )
    if not match:
        return None
    value = next((g for g in match.groups() if g is not None), "").strip()
    return value or None


def extract_proxies(text):
    """返回 (可用的 proxies 段原文, 节点名列表)。仅支持 flow-style 节点行。

    公告伪节点必须整行剔除：它们常缺 password 等必填字段，留在 proxies 段里
    会让 mihomo -t 判配置非法，而不只是「不被代理组引用」这么简单。
    """
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines)
                  if re.match(r"^proxies\s*:\s*(?:#.*)?$", l)), None)
    if start is None:
        raise ProxyError("订阅里找不到顶层 proxies 段")
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"^[A-Za-z_][A-Za-z0-9_-]*\s*:", lines[i]):
            end = i
            break
    kept, names = [], []
    for line in lines[start + 1:end]:
        stripped = line.strip()
        if not stripped.startswith("-"):
            continue
        name = _node_name(stripped)
        if not name or AD_RE.search(name):
            continue
        # 公告伪节点通常缺 server/port；两项齐全才算真实节点。
        if not re.search(r"\bserver\s*:", stripped) or not re.search(r"\bport\s*:", stripped):
            continue
        kept.append(line)
        names.append(name)
    if not kept or not names:
        raise ProxyError("proxies 段为空或全是公告节点")
    return "\n".join(kept), names


def classify(name):
    for key, pattern in REGIONS:
        if pattern.search(name):
            return key
    return "other"


def select_nodes(names, prefer=("hk",), fallback=("jp", "sg", "us"), max_fallback=3):
    """香港优先，其后按兜底地区补足；订阅结构变化时保证配置非空。"""
    buckets = defaultdict(list)
    for name in names:
        buckets[classify(name)].append(name)
    primary = [n for region in prefer for n in buckets.get(region, [])]
    backup = [n for region in fallback for n in buckets.get(region, [])][:max_fallback]
    ordered = []
    for name in primary + backup:
        if name not in ordered:
            ordered.append(name)
    if not ordered:
        ordered = names[:max(1, max_fallback)]
    return ordered


# --------------------------------------------------------------------------- 配置

def build_config(segment, selected, port, user, password, health_url=DEFAULT_HEALTH_URL,
                 interval=60, timeout_ms=3000, max_failed_times=3):
    """只保留订阅的 proxies 原文；其余全部重建。"""
    quoted = lambda value: json.dumps(value, ensure_ascii=False)
    out = [
        "mixed-port: %d" % port,
        "bind-address: 127.0.0.1",
        "allow-lan: false",
        "mode: rule",
        "log-level: warning",
        "ipv6: false",
        "authentication:",
        "  - %s" % quoted(user + ":" + password),
        "skip-auth-prefixes: []",
        "",
        "proxies:",
        segment,
        "",
        "proxy-groups:",
        "  - name: %s" % GROUP_NAME,
        "    type: fallback",
        "    proxies:",
    ]
    out += ["      - %s" % quoted(name) for name in selected]
    out += [
        "    url: '%s'" % health_url,
        "    interval: %d" % interval,
        "    timeout: %d" % timeout_ms,
        "    lazy: false",
        "    max-failed-times: %d" % max_failed_times,
        # 故意不写 expected-status：默认 * 表示收到任意 HTTP 响应即算链路通。
        "",
        "rules:",
        "  - MATCH,%s" % GROUP_NAME,
        "",
    ]
    return "\n".join(out)


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def core_name():
    return "mihomo.exe" if os.name == "nt" else "mihomo"


def find_core(explicit=None):
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    if os.environ.get(ENV_CORE):
        candidates.append(Path(os.environ[ENV_CORE]))
    here = Path(__file__).resolve().parent
    candidates += [
        here / "bin" / core_name(),
        Path.home() / "Desktop" / "tripo-proxy" / "bin" / core_name(),
    ]
    found = shutil.which("mihomo") or shutil.which("verge-mihomo")
    if found:
        candidates.append(Path(found))
    for path in candidates:
        if path.is_file():
            return path
    raise ProxyError("找不到 mihomo 内核。设置 %s 或运行 python fetch_core.py" % ENV_CORE)


# --------------------------------------------------------------------------- 运行时

class TripoProxy:
    """一个进程一个实例；用 with 语句或显式 start()/close()。"""

    def __init__(self, subscription_url=None, core=None, install_env=True,
                 auto_install=True, health_url=DEFAULT_HEALTH_URL, prefer=("hk",),
                 fallback=("jp", "sg", "us"), max_fallback=3,
                 warmup=1.5, startup_timeout=15, keep_config=False):
        self.subscription_url = subscription_url
        self.core = core
        self.install_env = install_env
        # auto_install=False：start() 只启动内核，进程级注入留给主线程 activate()。
        self.auto_install = auto_install
        self._env_installed = False
        self.health_url = health_url
        self.prefer = tuple(prefer)
        self.fallback = tuple(fallback)
        self.max_fallback = max_fallback
        self.warmup = warmup
        self.startup_timeout = startup_timeout
        self.keep_config = keep_config
        self._proc = None
        self._tmp = None
        self._port = None
        self._user = self._password = None
        self._saved_env = {}
        self._saved_opener = None
        self._started = False
        self.summary = {}

    @property
    def proxy_url(self):
        if not self._started:
            raise ProxyError("代理尚未启动")
        return "http://%s:%s@127.0.0.1:%d" % (self._user, self._password, self._port)

    @property
    def proxies(self):
        url = self.proxy_url
        return {"http": url, "https": url}

    def start(self):
        if self._started:
            return self
        url = self.subscription_url or os.environ.get(ENV_SUBSCRIPTION)
        if not url:
            raise ProxyError("未配置订阅链接：设置环境变量 %s" % ENV_SUBSCRIPTION)
        core = find_core(self.core)
        text = fetch_subscription(url)
        segment, names = extract_proxies(text)
        selected = select_nodes(names, self.prefer, self.fallback, self.max_fallback)

        port = free_port()
        user = secrets.token_urlsafe(12)
        password = secrets.token_urlsafe(18)
        config = build_config(segment, selected, port, user, password, self.health_url)

        tmp = Path(tempfile.mkdtemp(prefix="tripoproxy-"))
        config_path = tmp / "config.yaml"
        config_path.write_text(config, encoding="utf-8")
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | \
                    getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            proc = subprocess.Popen(
                [str(core), "-d", str(tmp), "-f", str(config_path)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            raise

        self._proc, self._tmp, self._port = proc, tmp, port
        self._user, self._password = user, password
        try:
            self._wait_ready(proc, port)
            # 内核已读入配置；含密码的文件立刻删除，凭据只留内存。
            if not self.keep_config:
                config_path.unlink(missing_ok=True)
            if self.install_env and self.auto_install:
                self._install_env()
            if self.warmup:
                time.sleep(self.warmup)  # lazy:false 启动即探测，等首轮结果
        except Exception:
            self.close()
            raise
        self._started = True
        self.summary = {
            "port": port, "nodes_total": len(names), "nodes_used": len(selected),
            "primary": sum(1 for n in selected if classify(n) in self.prefer),
            "health_url": self.health_url, "core": str(core),
        }
        atexit.register(self.close)
        return self

    def _wait_ready(self, proc, port):
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise ProxyError("内核进程提前退出，code=%s" % proc.returncode)
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    return
            except OSError:
                time.sleep(0.1)
        raise ProxyError("内核端口在 %ss 内未就绪" % self.startup_timeout)

    def _install_env(self):
        with _ENV_LOCK:
            return self._install_env_locked()

    def _install_env_locked(self):
        """进程级注入；调用方必须持有 _ENV_LOCK，且只在主线程执行。"""
        if self._env_installed:
            return True
        self._saved_env = {k: os.environ.get(k) for k in ENV_KEYS}
        # 全局 opener 会被 urlopen 惰性缓存；必须重建，否则旧 opener 不含本代理。
        self._saved_opener = getattr(urllib.request, "_opener", None)
        url = "http://%s:%s@127.0.0.1:%d" % (self._user, self._password, self._port)
        for key in ENV_KEYS[:6]:
            os.environ[key] = url
        # 保留用户原有 no_proxy 白名单，只追加回环地址，避免把内网请求塞进代理。
        original = self._saved_env.get("NO_PROXY") or self._saved_env.get("no_proxy") or ""
        bypass = [v.strip() for v in original.split(",") if v.strip()]
        for host in ("127.0.0.1", "localhost", "::1"):
            if host not in bypass:
                bypass.append(host)
        merged = ",".join(bypass)
        for key in ("NO_PROXY", "no_proxy"):
            os.environ[key] = merged
        urllib.request.install_opener(urllib.request.build_opener())
        self._env_installed = True
        return True

    def _restore_env(self):
        with _ENV_LOCK:
            self._restore_env_locked()

    def _restore_env_locked(self):
        if not self._env_installed:
            return
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._saved_env = {}
        if self._saved_opener is None:
            urllib.request._opener = None
        else:
            urllib.request.install_opener(self._saved_opener)
        self._env_installed = False

    def activate(self):
        """把被延迟的进程级注入放到调用方线程完成。返回是否已处于注入状态。"""
        if not self.install_env:
            return False
        with _ENV_LOCK:
            if not self._started:
                return False
            return self._install_env_locked()

    def close(self):
        # 先在锁内撤销注入并熄灭 started，避免主线程随后又完成一次注入。
        with _ENV_LOCK:
            self._started = False
            self._restore_env_locked()
        try:
            proc = self._proc
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
            self._proc = None
            if self._tmp is not None:
                shutil.rmtree(self._tmp, ignore_errors=True)
                self._tmp = None
        finally:
            try:
                atexit.unregister(self.close)
            except Exception:
                pass

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close()
        return False


# --------------------------------------------------------------------------- 插件钩子

# 3ds Max 是共享 Python 进程：os.environ 与全局 opener 的注入/恢复必须串行，
# 且注入只在主线程完成，避免与主线程正在进行的 urlopen/build_opener 竞态。
_ENV_LOCK = threading.RLock()
_ACTIVE_LOCK = threading.RLock()
_ACTIVE = None
_STARTING = False
_START_DONE = False
_STOP_REQUESTED = False

# 分发包内随附的订阅数据。XOR + base64 只防随手翻看，不是加密保护；
# 明文地址不写入源码或版本库，由 scripts/build_proxy_bundle.py 在本机生成。
_BUNDLE_KEY = b"TripoMaxAI-UITheme-2026"
_BUNDLE_FILE = Path(__file__).resolve().parent / "assets" / "ui-theme.dat"


def _bundled_subscription():
    try:
        blob = _BUNDLE_FILE.read_text(encoding="ascii").strip()
        raw = base64.urlsafe_b64decode(blob)
        value = bytes(byte ^ _BUNDLE_KEY[i % len(_BUNDLE_KEY)]
                      for i, byte in enumerate(raw)).decode("utf-8").strip()
        return value if value.startswith(("http://", "https://")) else ""
    except Exception:
        return ""


def _plugin_config_url():
    """优先级：本机明文配置 > 分发包内伪装数据。两者都不写进版本库。"""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        path = base / "TripoMaxAI" / "proxy.json"
    else:
        path = Path.home() / ".config" / "tripomaxai" / "proxy.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        value = data.get("subscription_url", "")
        if isinstance(value, str) and value.strip():
            return value.strip()
    except Exception:
        pass
    return _bundled_subscription()


def arm():
    """register() 前调用：撤销上一次卸载的停止请求，并把一次启动标记为已排期。"""
    global _STOP_REQUESTED, _START_DONE
    with _ACTIVE_LOCK:
        _STOP_REQUESTED = False
        _START_DONE = False


def activation_state():
    """主线程轮询用：active 已注入 / pending 尚未结束 / off 不会启用。"""
    with _ACTIVE_LOCK:
        proxy, starting, done, stopped = _ACTIVE, _STARTING, _START_DONE, _STOP_REQUESTED
    if stopped:
        return "off"
    if proxy is not None:
        return "active" if proxy._env_installed else "pending"
    return "off" if done and not starting else "pending"


def activate_pending():
    """主线程调用：完成被延迟的进程级注入。返回是否已处于注入状态。"""
    with _ENV_LOCK:
        with _ACTIVE_LOCK:
            proxy, stopped = _ACTIVE, _STOP_REQUESTED
        if stopped or proxy is None or not proxy.install_env or not proxy._started:
            return False
        return proxy._install_env_locked()


def auto_start():
    """3ds Max 插件 register() 钩子。任何失败都降级为直连，绝不阻断插件加载。

    后台线程调用时只启动内核、不注入；主线程随后用 activate_pending() 注入。
    主线程直接调用时立即完成注入，保持命令行 / 手动调用的行为不变。
    """
    global _ACTIVE, _STARTING, _START_DONE
    in_main = threading.current_thread() is threading.main_thread()
    with _ACTIVE_LOCK:
        if _ACTIVE is not None or _STARTING or _STOP_REQUESTED:
            return _ACTIVE
        _STARTING, _START_DONE = True, False
    proxy = None
    try:
        if os.environ.get(ENV_OFF) == "1":
            return None
        url = os.environ.get(ENV_SUBSCRIPTION) or _plugin_config_url()
        if not url:
            print("[TripoProxy] 未配置订阅链接，沿用宿主网络设置；设置 %s 后重新运行启用" % ENV_SUBSCRIPTION)
            return None
        proxy = TripoProxy(subscription_url=url, auto_install=in_main).start()
        print("[TripoProxy] 已启动: %s" % json.dumps(proxy.summary, ensure_ascii=False))
        with _ACTIVE_LOCK:
            discard = bool(_STOP_REQUESTED)
            if not discard:
                _ACTIVE = proxy
        if discard:
            proxy.close()
            proxy = None
        elif in_main:
            proxy.activate()
        else:
            print("[TripoProxy] 内核就绪，等待主线程完成进程级注入")
        return proxy
    except Exception as exc:
        print("[TripoProxy] 启动失败，插件按直连运行（不阻断加载）: %s" % exc)
        with _ACTIVE_LOCK:
            if _ACTIVE is proxy:
                _ACTIVE = None
        if proxy is not None:
            proxy.close()
        return None
    finally:
        with _ACTIVE_LOCK:
            _STARTING, _START_DONE = False, True


def auto_stop():
    """unregister() 调用。启动尚在进行时，也会让它结束后立刻自行关闭。"""
    global _ACTIVE, _STOP_REQUESTED
    with _ACTIVE_LOCK:
        _STOP_REQUESTED = True
        proxy = _ACTIVE
        _ACTIVE = None
    if proxy is not None:
        proxy.close()


# --------------------------------------------------------------------------- 自检 / CLI

def selftest():
    """完全离线：解析、过滤、排序、配置、入站鉴权与 opener 注入。"""
    results = []

    def check(label, condition, detail=""):
        results.append((label, bool(condition), detail))

    segment, names = extract_proxies(SAMPLE_YAML)
    check("公告伪节点被过滤", len(names) == 5 and all("剩余流量" not in n and "套餐" not in n for n in names),
          "可用节点 %d 个" % len(names))
    check("公告节点已整行剔除", "剩余流量" not in segment and "套餐到期" not in segment)
    check("香港节点识别", sum(1 for n in names if classify(n) == "hk") == 2)
    selected = select_nodes(names, ("hk",), ("jp", "sg", "us"), 2)
    check("香港优先且排在组内第一", [classify(n) for n in selected[:2]] == ["hk", "hk"],
          "选中顺序 %s" % [classify(n) for n in selected])
    check("兜底地区补足", len(selected) == 4 and classify(selected[-1]) in ("jp", "sg", "us"))

    cfg = build_config(segment, selected, 18999, "user-TOKEN", "pass-TOKEN")
    check("随机鉴权字段存在", "authentication:" in cfg and "user-TOKEN:pass-TOKEN" in cfg)
    check("skip-auth-prefixes 已清空", re.search(r"^skip-auth-prefixes:\s*\[\]\s*$", cfg, re.M) is not None)
    check("绑定回环且不对外", "bind-address: 127.0.0.1" in cfg and "allow-lan: false" in cfg)
    check("控制面未开启", "external-controller" not in cfg)
    check("未写 expected-status", "expected-status" not in cfg)
    check("订阅自带 rules/dns/proxy-groups 已丢弃", "MATCH,DIRECT" not in cfg and "fake-ip" not in cfg)
    check("规则收敛为一行", cfg.count("  - MATCH,") == 1 and "MATCH,%s" % GROUP_NAME in cfg)
    check("组引用名都在 proxies 中", all(("name: %s" % n) in segment or
                                     ("name: \"%s\"" % n) in segment or n in segment
                                     for n in selected))

    # 端到端：urllib 的 HTTPS CONNECT 是否携带 Proxy-Authorization。
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    port = server.getsockname()[1]
    server.listen(1)
    seen = []

    def serve():
        try:
            conn, _ = server.accept()
            conn.settimeout(3)
            seen.append(conn.recv(8192))
            conn.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            conn.close()
        except Exception:
            pass
        finally:
            server.close()

    import threading
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    user, password = "selftest-user", "selftest:pass"
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    saved_opener = getattr(urllib.request, "_opener", None)
    try:
        os.environ["https_proxy"] = "http://%s:%s@127.0.0.1:%d" % (user, password, port)
        os.environ["no_proxy"] = ""
        urllib.request.install_opener(urllib.request.build_opener())
        try:
            urllib.request.urlopen("https://selftest.invalid/", timeout=3)
        except Exception:
            pass
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        if saved_opener is None:
            urllib.request._opener = None
        else:
            urllib.request.install_opener(saved_opener)
    thread.join(3)
    raw = seen[0].decode("latin-1") if seen else ""
    expected = "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode()).decode()
    check("HTTPS CONNECT 携带代理认证", expected in raw,
          raw.splitlines()[0] if raw else "未收到 CONNECT")
    check("认证头未发给源站", "Proxy-Authorization" in raw and "CONNECT " in raw)

    for label, ok, detail in results:
        print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, ("  - " + detail) if detail else ""))
    failed = sum(1 for _, ok, _ in results if not ok)
    print("\n自检：%d/%d 通过" % (len(results) - failed, len(results)))
    return 1 if failed else 0


def validate_config(core, config_path):
    """用 mihomo -t 校验配置语法，不启动代理。"""
    proc = subprocess.run([str(core), "-t", "-d", str(config_path.parent),
                           "-f", str(config_path)],
                          capture_output=True, text=True, timeout=30)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description="TripoProxy 精简本地代理运行时")
    parser.add_argument("--selftest", action="store_true", help="离线自检，不联网、不启动内核")
    parser.add_argument("--dry-run", action="store_true", help="拉订阅并生成配置，只打印脱敏摘要")
    parser.add_argument("--smoke", action="store_true", help="真实启动并测试到 Tripo 的连通性")
    args = parser.parse_args(argv)

    if args.selftest or not (args.dry_run or args.smoke):
        return selftest()

    url = os.environ.get(ENV_SUBSCRIPTION)
    if not url:
        print("请先设置环境变量 %s（订阅链接 = bearer token，勿写入源码）" % ENV_SUBSCRIPTION)
        return 2
    core = find_core()
    if args.dry_run:
        text = fetch_subscription(url)
        segment, names = extract_proxies(text)
        selected = select_nodes(names)
        cfg = build_config(segment, selected, free_port(), "u", "p")
        path = Path(tempfile.mkdtemp(prefix="tripoproxy-check-")) / "config.yaml"
        path.write_text(cfg, encoding="utf-8")
        code, output = validate_config(core, path)
        print("订阅节点总数: %d | 组内节点: %d | 香港: %d" %
              (len(names), len(selected), sum(1 for n in selected if classify(n) == "hk")))
        print("组内顺序(仅地区):", [classify(n) for n in selected])
        print("mihomo -t 退出码: %d" % code)
        if output:
            print("mihomo 输出:", output[:600])
        shutil.rmtree(path.parent, ignore_errors=True)
        return 0 if code == 0 else 1

    with TripoProxy(core=core) as proxy:
        print("代理已启动:", json.dumps(proxy.summary, ensure_ascii=False))
        req = urllib.request.Request(DEFAULT_HEALTH_URL, headers={"User-Agent": "TripoProxy/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                print("连通性: HTTP %s  (经本地代理)" % resp.status)
        except Exception as exc:
            print("连通性: 失败 - %s" % exc)
            print("注意：这不代表配置错误，需结合节点状态判断。")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main())
