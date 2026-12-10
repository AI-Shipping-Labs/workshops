"""Server-owned conversation sessions.

The browser only keeps an opaque `session_id`. The conversation itself lives
here, written by the server: the user's question and the final answer of each
turn. The model never sees history that a client sent.

`SessionStore` is the interface; `MemorySessionStore` keeps everything in one
process. A SQLite or Redis store only needs the same three methods.
"""

import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field

IDLE_TIMEOUT = 30 * 60   # seconds without a turn before a session expires
MAX_TURNS = 10           # exchanges (question + answer) kept per session
MAX_SESSIONS = 10_000    # sessions kept in memory, least recently used evicted

ANONYMOUS = "anonymous"


def owner_of(user: dict | None) -> str:
    """The identity a session is bound to."""
    return f"user:{user['id']}" if user else ANONYMOUS


@dataclass
class Session:
    id: str
    owner: str
    messages: list[dict] = field(default_factory=list)  # [{role, content}], oldest first
    last_used: float = field(default_factory=time.monotonic)


class SessionStore:
    def create(self, owner: str) -> Session: ...

    def get(self, session_id: str, owner: str) -> Session | None:
        """The session, or None if it's unknown, expired or owned by someone else."""

    def append(self, session_id: str, owner: str, question: str, answer: str) -> None: ...


class MemorySessionStore(SessionStore):
    def __init__(self, idle_timeout=IDLE_TIMEOUT, max_turns=MAX_TURNS, max_sessions=MAX_SESSIONS):
        self.idle_timeout = idle_timeout
        self.max_turns = max_turns
        self.max_sessions = max_sessions
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._lock = threading.Lock()

    def _live(self, session_id: str, owner: str) -> Session | None:
        s = self._sessions.get(session_id)
        if s is None:
            return None
        if time.monotonic() - s.last_used > self.idle_timeout:
            del self._sessions[session_id]
            return None
        if not secrets.compare_digest(s.owner, owner):
            return None  # same answer as "unknown": don't reveal that it exists
        return s

    def create(self, owner: str) -> Session:
        with self._lock:
            s = Session(id=secrets.token_urlsafe(24), owner=owner)  # 192 bits
            self._sessions[s.id] = s
            while len(self._sessions) > self.max_sessions:
                self._sessions.popitem(last=False)
            return s

    def get(self, session_id: str, owner: str) -> Session | None:
        with self._lock:
            s = self._live(session_id, owner)
            if s is None:
                return None
            s.last_used = time.monotonic()
            self._sessions.move_to_end(session_id)
            # a copy, so a running agent never sees a half-written turn
            return Session(id=s.id, owner=s.owner, messages=list(s.messages), last_used=s.last_used)

    def append(self, session_id: str, owner: str, question: str, answer: str) -> None:
        with self._lock:
            s = self._live(session_id, owner)
            if s is None:
                return  # expired or evicted while the agent ran; the answer was still returned
            s.messages += [{"role": "user", "content": question},
                           {"role": "assistant", "content": answer}]
            del s.messages[:-2 * self.max_turns]
            s.last_used = time.monotonic()
            self._sessions.move_to_end(session_id)
