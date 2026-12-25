"""Browser presence, user activity and deferred shutdown policy."""
import math
import re
import threading
import time


CLIENT_ID = re.compile(r"[A-Za-z0-9_-]{16,128}\Z")
DEFAULT_IDLE_MINUTES = 15
LATE_HEARTBEAT_GRACE = 15


class LifecycleManager:
    def __init__(self, lease_seconds=120, shutdown_grace_seconds=120,
                 startup_grace_seconds=180, warning_seconds=30, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._lease = lease_seconds
        self._grace = shutdown_grace_seconds
        self._warning = warning_seconds
        self._clients = {}
        self._last_activity = None
        self._empty_deadline = clock() + startup_grace_seconds
        self._manual = False
        self._deadline = None

    def heartbeat(self, client_id, active=False, keep_open=False):
        if not isinstance(client_id, str) or not CLIENT_ID.fullmatch(client_id):
            raise ValueError("Identificador de pestaña no válido.")
        if not isinstance(active, bool) or not isinstance(keep_open, bool):
            raise ValueError("Actividad de pestaña no válida.")
        with self._lock:
            now = self._clock()
            if active or keep_open or self._last_activity is None:
                self._last_activity = now
                if keep_open or (active and self._deadline is not None):
                    self._manual = False
                self._deadline = None
            self._clients[client_id] = now

    def leave(self, client_id):
        if not isinstance(client_id, str) or not CLIENT_ID.fullmatch(client_id):
            raise ValueError("Identificador de pestaña no válido.")
        with self._lock:
            if self._clients.pop(client_id, None) is not None and not self._clients:
                self._empty_deadline = self._clock() + self._grace
                self._deadline = None

    def close_after_queue(self):
        with self._lock:
            self._manual = True
            self._deadline = None

    def state(self, busy=False, idle_enabled=True, idle_minutes=DEFAULT_IDLE_MINUTES):
        with self._lock:
            now = self._clock()
            for client, seen in list(self._clients.items()):
                if now - seen >= self._lease:
                    del self._clients[client]
                    if not self._clients:
                        # Already waited a full lease. Allow one late heartbeat, not another two minutes.
                        self._empty_deadline = now + min(self._grace, LATE_HEARTBEAT_GRACE)
                        self._deadline = None

            reason = None
            if self._manual:
                reason = "manual"
            elif not self._clients:
                if now >= self._empty_deadline:
                    reason = "no_clients"
            elif idle_enabled and now - self._last_activity >= idle_minutes * 60:
                reason = "idle"

            phase, remaining = "running", None
            if reason is None or busy:
                self._deadline = None
                if reason:
                    phase = "pending"
            elif reason == "no_clients":
                phase = "closing"
            else:
                if self._deadline is None:
                    self._deadline = now + self._warning
                remaining = max(0, math.ceil(self._deadline - now))
                phase = "countdown" if remaining else "closing"
            return {
                "phase": phase, "reason": reason, "remaining_seconds": remaining,
                "busy": busy, "idle_enabled": idle_enabled, "idle_minutes": idle_minutes,
                "grace_seconds": self._grace, "warning_seconds": self._warning,
            }

    def should_shutdown(self):
        return self.state()["phase"] == "closing"
