"""Phase 4: conversation sessions for the local MVP.

- Session IDs are issued by the server (`secrets.token_urlsafe(24)`), never chosen by the
  client: an unknown or expired ID gets a fresh session, so one browser can't adopt
  another's conversation by guessing or replaying an ID.
- State lives in LangGraph's InMemorySaver, one thread per session. `BoundedSaver` keeps
  only the latest checkpoint of each thread and drops whole threads after `ttl` seconds
  idle or when more than `max_sessions` exist (least recently used first).
- What is stored per session is `context.py`'s small record (topic, intent, filters,
  directory provider IDs, turn count). Questions, answers and evidence are cleared by the
  graph's `update_session` node before the checkpoint is written.
- In memory and per process: lost on restart, not shared between server workers.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from collections import OrderedDict

from langgraph.checkpoint.memory import InMemorySaver

from .graph import build_graph

SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{32}$")


class BoundedSaver(InMemorySaver):
    """InMemorySaver that keeps one checkpoint per thread and forgets idle or excess threads."""

    def __init__(self, ttl: float = 1800, max_sessions: int = 500):
        super().__init__()
        self.ttl, self.max_sessions = ttl, max_sessions
        self.seen: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def put(self, config, checkpoint, metadata, new_versions):
        out = super().put(config, checkpoint, metadata, new_versions)
        tid, ns = config["configurable"]["thread_id"], config["configurable"].get("checkpoint_ns", "")
        with self._lock:
            # keep only the newest checkpoint and the channel values it points to
            latest = checkpoint["id"]
            for cid in [c for c in self.storage[tid][ns] if c != latest]:
                del self.storage[tid][ns][cid]
            live = {(tid, ns, ch, v) for ch, v in checkpoint["channel_versions"].items()}
            for k in [k for k in self.blobs if k[0] == tid and k[1] == ns and k not in live]:
                del self.blobs[k]
            for k in [k for k in self.writes if k[0] == tid and k[1] == ns and k[2] != latest]:
                del self.writes[k]
        return out

    def touch(self, tid: str) -> None:
        with self._lock:
            self.seen[tid] = time.monotonic()
            self.seen.move_to_end(tid)

    def alive(self, tid: str) -> bool:
        with self._lock:
            t = self.seen.get(tid)
            return t is not None and time.monotonic() - t <= self.ttl

    def sweep(self) -> None:
        now = time.monotonic()
        with self._lock:
            old = [t for t, ts in self.seen.items() if now - ts > self.ttl]
            while len(self.seen) - len(old) > self.max_sessions:
                old.append(next(t for t in self.seen if t not in old))
            for t in old:
                self.seen.pop(t, None)
        for t in old:
            self.delete_thread(t)

    def forget(self, tid: str) -> None:
        with self._lock:
            self.seen.pop(tid, None)
        self.delete_thread(tid)

    def count(self) -> int:
        return len(self.seen)


class Sessions:
    def __init__(self, ttl: float = 1800, max_sessions: int = 500):
        self.saver = BoundedSaver(ttl, max_sessions)
        self.app = build_graph().compile(checkpointer=self.saver)

    def resolve(self, session_id: str | None) -> tuple[str, bool]:
        """Return (session id to use, whether it is new). Only live, server-issued IDs are reused."""
        self.saver.sweep()
        if session_id and SESSION_ID.match(session_id) and self.saver.alive(session_id):
            self.saver.touch(session_id)
            return session_id, False
        sid = secrets.token_urlsafe(24)
        self.saver.touch(sid)
        return sid, True

    def config(self, session_id: str) -> dict:
        return {"configurable": {"thread_id": session_id}}

    def context(self, session_id: str) -> dict:
        snap = self.app.get_state(self.config(session_id))
        return (snap.values or {}).get("session") or {}

    def has_context(self, session_id: str) -> bool:
        s = self.context(session_id)
        return bool(s.get("provider_ids") or s.get("topic"))

    def end(self, session_id: str | None) -> None:
        if session_id and SESSION_ID.match(session_id):
            self.saver.forget(session_id)
