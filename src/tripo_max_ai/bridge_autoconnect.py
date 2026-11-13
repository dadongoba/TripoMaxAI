"""Pure policy for auto-connecting the official Studio DCC bridge.

TripoMaxAI owns the local 60630 WebSocket service and starts it at
``register()``.  The *other* half of the link lives in the official Studio
web page: the "send to 3D software / 3ds Max" switch has to be turned on so
the page dials back into Max.  This module decides **when** to ask for that
switch, and deliberately does not know anything about Qt, CDP or Max.

Hard gates (all intentional, all covered by offline verification):

* ``armed`` can only become True through ``login_ready()`` — i.e. after the
  user's own Studio session/login was confirmed.  The watchdog never starts
  a browser, never logs in and never creates a session by itself.
* Only ``region == 'cn'`` callers may drive this policy (enforced by the
  widget, documented here).
* A successful ``session.bridge_connect`` is idempotent on the official page
  (``already_on``); the policy still watches the real connection state and
  re-tries with backoff if the WebSocket never comes up or later drops.
* Authentication / region failures stop the watchdog instead of hammering
  the official page; the next successful login re-arms it.

All timing inputs are caller-supplied monotonic seconds, so the state machine
is fully testable offline with fixed numbers.
"""
from __future__ import annotations

# Errors that mean "the human must act"; retrying these in a loop is useless.
AUTH_ERRORS = frozenset({
    "authentication_or_permission_required",
    "wrong_region",
    "session_unavailable",
    "client_unavailable",
    "edge_not_found",
    "cdp_unavailable",
})

BACKOFF_SECONDS = (2, 5, 10, 20, 30)
SERVICE_COOLDOWN_SECONDS = 10
LINK_TIMEOUT_SECONDS = 20
BUSY_RECHECK_SECONDS = 2


class AutoConnectPolicy:
    """Decide the next action for the auto-connect watchdog."""

    def __init__(self, enabled: bool = True):
        self.enabled = bool(enabled)
        self.armed = False              # login / Studio session confirmed
        self.connected = False          # official page dialled back into 60630
        self.fatal = ""                 # needs a human, e.g. re-login
        self.last_error = ""
        self.attempts = 0
        self._was_connected = False
        self._last_attempt_at = None
        self._last_success_at = None
        self._last_service_ensure_at = None

    # ------------------------------------------------------------------
    # Gate control
    # ------------------------------------------------------------------

    def set_enabled(self, enabled: bool):
        self.enabled = bool(enabled)
        if not self.enabled:
            self.attempts = 0
        return 0 if self.enabled and self.can_attempt() else None

    def login_ready(self):
        """User's Studio session / login confirmed -> try once immediately.

        This is the ONLY method that arms the watchdog.  It is called after a
        successful asset read, a successful session open, or a successful
        workspace switch — never at plugin startup.
        """
        self.armed = True
        self.fatal = ""
        self.last_error = ""
        self.attempts = 0
        self._last_success_at = None
        return 0 if self.enabled and not self.connected else None

    def login_lost(self):
        """Session died / region changed / settings saved -> disarm."""
        self.armed = False
        self.attempts = 0
        self._last_success_at = None
        return None

    def manual_retry(self):
        """User pressed the manual button: clear a fatal stop and go now."""
        self.fatal = ""
        return 0 if self.enabled else None

    def can_attempt(self):
        return bool(self.enabled and self.armed and not self.connected
                    and not self.fatal)

    def mark_attempt(self, now: float):
        """Record a request about to be sent. False means 'do not send'."""
        if not self.can_attempt():
            return False
        self._last_attempt_at = now
        return True

    # ------------------------------------------------------------------
    # Result of a ``session.bridge_connect`` request
    # ------------------------------------------------------------------

    def request_result(self, ok: bool, error: str = "", now: float = 0.0):
        """Return ``(delay_seconds_or_None, action)``.

        A successful request does NOT mean the WebSocket is up; the caller's
        periodic ``bridge_state()`` keeps watching.  A transient failure backs
        off, an auth failure stops the loop until the next login.
        """
        if ok:
            self.last_error = ""
            self.attempts = 0
            self._last_success_at = now
            return None, "await_link"
        error = str(error or "")
        self.last_error = error
        if error in AUTH_ERRORS:
            self.fatal = error
            return None, "needs_login"
        self.attempts += 1
        delay = BACKOFF_SECONDS[min(self.attempts - 1,
                                    len(BACKOFF_SECONDS) - 1)]
        return delay, "retry"

    # ------------------------------------------------------------------
    # Periodic observation of the local service / real connection state
    # ------------------------------------------------------------------

    def bridge_state(self, connected: bool, service_listening: bool,
                     now: float):
        """Return ``(delay_seconds_or_None, action)`` for the ~1.5 s poll."""
        previous = self._was_connected
        self._was_connected = bool(connected)
        self.connected = bool(connected)
        if not self.enabled:
            return None, "idle"
        if not service_listening:
            # 60630 died: heal the local service, do NOT touch the web page.
            # This is independent of login state: it never opens a browser.
            last = self._last_service_ensure_at
            if last is None or now - last >= SERVICE_COOLDOWN_SECONDS:
                self._last_service_ensure_at = now
                return SERVICE_COOLDOWN_SECONDS, "ensure_service"
            return None, "wait_service"
        if not self.armed or self.fatal:
            return None, "idle"
        if connected:
            self.attempts = 0
            self.last_error = ""
            return None, "connected"
        if previous and not connected:
            # Dropped link: try again at once, with a fresh backoff ladder.
            self.attempts = 0
            self._last_success_at = None
            return 0, "retry_disconnect"
        if (self._last_success_at is not None
                and now - self._last_success_at >= LINK_TIMEOUT_SECONDS):
            # Switch is on but Max never saw a client: one idempotent re-check.
            self._last_success_at = now
            return 0, "retry_link_timeout"
        return None, "monitor"

    # ------------------------------------------------------------------
    # Human-readable status for the UI label
    # ------------------------------------------------------------------

    def describe(self):
        if not self.enabled:
            return "自动连接：已关闭（可在会话设置中开启）"
        if self.fatal:
            return "自动连接：需要重新登录 Studio（%s）" % self.fatal
        if not self.armed:
            return "自动连接：等待登录 / Studio 会话"
        if self.connected:
            return "自动连接：已连接（断联将自动重试）"
        if self.attempts:
            return "自动连接：第 %d 次重试%s" % (
                self.attempts,
                "（%s）" % self.last_error if self.last_error else "")
        return "自动连接：准备尝试连接 3ds Max"
