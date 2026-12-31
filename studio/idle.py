"""Adaptive leases for idle, recoverable ACP processes. No timers for one-shot CLIs."""
import asyncio
from contextlib import suppress
from dataclasses import dataclass
import time


@dataclass
class Lease:
    since: float
    delay: float = 0
    timer: object = None


class AdaptiveIdle:
    """A lease is tied to a Bridge session, never to a process name or engine."""
    settled_seconds = 20
    active_seconds = 60
    queued_seconds = 120

    def __init__(self, *args, **kwargs):
        self.leases = {}
        self.releasing = {}
        self.release_failures = set()
        self.resources_changed = None
        self.waiting_sessions = set()
        self.working_sessions = set()
        super().__init__(*args, **kwargs)

    def _cancel_idle(self, session_id):
        lease = self.leases.pop(session_id, None)
        if lease and lease.timer:
            lease.timer.cancel()
        super()._cancel_idle(session_id)

    def _arm(self, sid):
        lease = self.leases[sid]
        delay = (self.queued_seconds if sid in self.waiting_sessions else
                 self.active_seconds if sid in self.working_sessions else self.settled_seconds)
        if lease.timer and lease.delay == delay:
            return
        if lease.timer:
            lease.timer.cancel()
        lease.delay = delay
        loop = asyncio.get_running_loop()
        lease.timer = loop.call_at(lease.since + delay, self._expire, sid, lease)

    def _schedule_idle(self, session_id):
        adapter = self._adapters.get(session_id)
        session = self.sessions.get(session_id)
        if (not session or session.agent not in ("opencode", "antigravity") or not adapter
                or not adapter.resident or not session.native_session_id or not adapter.can_revive()):
            return super()._schedule_idle(session_id)
        self._cancel_idle(session_id)
        if not self._stopping:
            self.release_failures.discard(session_id)
            self.leases[session_id] = Lease(asyncio.get_running_loop().time())
            self._arm(session_id)

    def retime(self, st):
        waiting = set()
        working = set()
        if st.get("status") == "running" and not st.get("pauseRequested"):
            queued = {j["role"] for j in st.get("queue", [])}
            for row in st.get("turns", []):
                if row.get("session"):
                    working.add(row["session"])
                    if row["role"] in queued:
                        waiting.add(row["session"])
        if (waiting, working) != (self.waiting_sessions, self.working_sessions):
            self.waiting_sessions, self.working_sessions = waiting, working
            for sid in self.leases:
                self._arm(sid)

    def runtime(self, sid):
        session = self.sessions.get(sid)
        if not session or session.agent not in ("opencode", "antigravity"):
            return None
        if sid in self.releasing:
            return {"state": "releasing"}
        if sid in self.release_failures:
            return {"state": "unknown"}
        if sid in self.leases:
            lease = self.leases[sid]
            due = lease.since + lease.delay - asyncio.get_running_loop().time()
            return {"state": "idle", "delay": lease.delay, "until": int((time.time()+due)*1000)}
        state = getattr(session.proc_state, "value", "")
        return {"state": "released" if state == "idle_unloaded" else "active" if self._busy_task(sid) else "unknown"}

    def _changed(self):
        if self.resources_changed and not self._stopping:
            with suppress(Exception):
                self.resources_changed()

    def _expire(self, sid, lease):
        if self.leases.get(sid) is not lease:
            return
        self.leases.pop(sid)
        if self._stopping or self._busy_task(sid) or sid in self.releasing:
            return
        adapter, session = self._adapters.get(sid), self.sessions.get(sid)
        if not adapter or not session or not session.native_session_id or not adapter.can_revive():
            return
        self.releasing[sid] = asyncio.create_task(self._release(sid, session, adapter))
        self._changed()

    async def _release(self, sid, session, adapter):
        try:
            if self._busy_task(sid) or self._adapters.get(sid) is not adapter:
                return
            await adapter.shutdown(session)
            if self._adapters.get(sid) is adapter:
                del self._adapters[sid]
                session.proc_state = type(session.proc_state).idle_unloaded
                self.save()
        except Exception:
            self.release_failures.add(sid)
        finally:
            self.releasing.pop(sid, None)
            self._changed()

    async def dispatch_task(self, agent, message, cwd=None, session_id=None, **kwargs):
        # A resume may arrive as shutdown starts. Never cancel a half-closed
        # transport or send a prompt through it. Do not delay unrelated agents.
        if session_id:
            self._cancel_idle(session_id)
            closing = self.releasing.get(session_id)
            if closing:
                await asyncio.shield(closing)
        try:
            return await super().dispatch_task(agent, message, cwd=cwd, session_id=session_id, **kwargs)
        except BaseException:
            if session_id and session_id in self._adapters and not self._busy_task(session_id):
                self._schedule_idle(session_id)
            raise

    async def stop(self):
        self.resources_changed = None
        for sid in list(self.leases):
            self._cancel_idle(sid)
        if self.releasing:
            await asyncio.gather(*self.releasing.values(), return_exceptions=True)
        await super().stop()
