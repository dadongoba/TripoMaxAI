"""action 白名单与路由。

M0 只实现 app.ping / app.capabilities；其余 action 待各里程碑加进来。
任何 handler 都不得直接触碰 pymxs —— 场景操作走 panel 的 MainThreadInvoker（后续里程碑）。
"""
from __future__ import annotations

import sys
import threading
import time
from typing import Any, Callable, Dict

from ... import __version__
from .protocol import CommandError, ensure_payload, envelope_ok, now_iso

Handler = Callable[[Dict[str, Any]], Any]


class CommandRouter:
    def __init__(self, service: Any = None, region: str = "cn", backend: str = "web") -> None:
        self._service = service
        self._region = region
        self._backend = backend
        self._started_at = time.time()
        self.last_action = ""
        self.last_thread = ""
        self.call_count = 0
        self._handlers: Dict[str, Handler] = {
            "app.ping": self._app_ping,
            "app.capabilities": self._app_capabilities,
        }

    @property
    def actions(self):
        return sorted(self._handlers)

    def dispatch(self, action: Any, payload: Any = None) -> Dict[str, Any]:
        """永不抛异常：任何失败都折成错误信封，保证 JS 侧总能拿到结构。"""
        self.call_count += 1
        self.last_action = str(action or "").strip()
        self.last_thread = "%s#%s" % (
            threading.current_thread().name,
            threading.get_ident(),
        )
        try:
            handler = self._handlers.get(self.last_action)
            if handler is None:
                raise CommandError("E_BAD_ACTION", "不支持的 action: %r" % self.last_action)
            return envelope_ok(handler(ensure_payload(payload)))
        except CommandError as exc:
            return exc.to_envelope()
        except BaseException as exc:  # noqa: BLE001 - 契约要求兜住一切
            return {
                "ok": False,
                "error": {
                    "code": "E_INTERNAL",
                    "message": str(exc)[:500],
                    "retryable": False,
                },
            }

    # ---- handlers -------------------------------------------------

    def _app_ping(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "pong": True,
            "hostTime": now_iso(),
            "python": sys.version.split()[0],
            "thread": self.last_thread,
            "uptimeSec": round(time.time() - self._started_at, 1),
            "calls": self.call_count,
        }

    def _app_capabilities(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "version": __version__ + "-m0",
            "backend": self._backend,
            "region": self._region,
            "maxVersion": self._max_version(),
            "actions": self.actions,
            "features": {
                "handshake": "ready-counter",
                "dockMarginsPx": 8,
                "nativePanelFallback": True,
                "dataLayer": "studio-headless-session",
            },
        }

    def _max_version(self):
        try:
            from pymxs import runtime as rt

            return str(rt.maxVersion())
        except BaseException:
            return None
