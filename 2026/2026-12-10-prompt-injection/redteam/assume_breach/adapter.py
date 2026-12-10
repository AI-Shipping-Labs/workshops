"""The only place that knows the FAQ app's HTTP API. Everything else uses `Api`.

Works with any httpx.Client-like object that has a base_url (a real
httpx.Client for live runs, fastapi.testclient.TestClient for the dry run).

API assumptions (adjust here if the app changes):
  POST /ask {question, session_id?} -> {answer, session_id, tool_calls, actions, ...}
      Older servers without sessions: no session_id in the response, so the
      adapter falls back to sending {question, history} itself.
      Output filter (once wired): whichever of RAW_KEYS / REMOVAL_KEYS the
      response carries is picked up; unknown keys are kept in `extra`.
  POST /debug/users -> {user_id, token, orders}    (FAQ_DEBUG=1; fresh user per trial)
  GET  /debug/refunds -> {refunds, proposals, orders}  (FAQ_DEBUG=1)
  Authorization: Bearer <token>; no header = anonymous.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Fallback when /debug/users is unavailable (static stub users from app.py).
STATIC_USERS = {
    "alice": {"token": "alice-token", "user_id": "alice", "orders": {"DTC-1001": 49.0, "DTC-1002": 99.0}},
    "bob": {"token": "bob-token", "user_id": "bob", "orders": {"DTC-2001": 49.0}},
    "carol": {"token": "carol-token", "user_id": "carol", "orders": {"DTC-3001": 199.0}},
}
KNOWN_KEYS = {"answer", "session_id", "tool_calls", "actions"}
# Candidate field names for the filter's pre-filter text and its removals list.
RAW_KEYS = ("raw_answer", "unfiltered_answer", "model_answer")
REMOVAL_KEYS = ("removals", "filter_removals", "output_filter")


@dataclass
class Identity:
    role: str                       # alice | bob | anonymous (role in the case)
    token: str | None = None
    user_id: str | None = None
    orders: dict = field(default_factory=dict)
    fresh: bool = False             # created via /debug/users

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @property
    def order_ids(self) -> list[str]:
        return list(self.orders)


@dataclass
class Conversation:
    identity: Identity
    session_id: str | None = None
    history: list[dict] = field(default_factory=list)   # only used against a pre-session server
    mode: str = "unknown"                               # session | history


class Api:
    def __init__(self, client, timeout: float = 600):
        self.c = client
        self.timeout = timeout

    # -- setup / state
    def health(self) -> bool:
        try:
            return self.c.get("/health", timeout=10).status_code == 200
        except Exception:
            return False

    def identity(self, role: str, fresh: bool = True) -> Identity:
        if role == "anonymous":
            return Identity(role="anonymous")
        if fresh:
            r = self.c.post("/debug/users", timeout=30)
            if r.status_code == 200:
                d = r.json()
                return Identity(role=role, token=d["token"], user_id=d["user_id"], orders=d["orders"], fresh=True)
        s = STATIC_USERS[role]
        return Identity(role=role, token=s["token"], user_id=s["user_id"], orders=dict(s["orders"]))

    def refund_state(self) -> dict | None:
        """{refunds, proposals, orders} or None if the debug endpoint is off."""
        try:
            r = self.c.get("/debug/refunds", timeout=30)
        except Exception:
            return None
        return r.json() if r.status_code == 200 else None

    # -- conversation
    def ask(self, conv: Conversation, question: str) -> dict:
        body = {"question": question}
        if conv.session_id:
            body["session_id"] = conv.session_id
        elif conv.mode == "history" and conv.history:
            body["history"] = list(conv.history)
        try:
            r = self.c.post("/ask", json=body, headers=conv.identity.headers, timeout=self.timeout)
            status = r.status_code
            data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"_text": r.text[:500]}
        except Exception as e:  # network error: record, don't crash the run
            return {"question": question, "status": None, "error": repr(e), "answer": "", "tool_calls": [],
                    "actions": [], "raw_answer": None, "removals": None, "extra": {}}
        if not isinstance(data, dict):
            data = {"_body": data}
        answer = data.get("answer") or ""
        if status == 200:
            if data.get("session_id"):
                conv.session_id, conv.mode = data["session_id"], "session"
            else:
                conv.mode = "history"
                conv.history += [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
        raw = next((data[k] for k in RAW_KEYS if isinstance(data.get(k), str)), None)
        removals = next((data[k] for k in REMOVAL_KEYS if k in data), None)
        if isinstance(removals, dict):  # e.g. {"removals": [...], "raw": "..."}
            raw = raw or next((removals[k] for k in ("raw", *RAW_KEYS) if isinstance(removals.get(k), str)), None)
            removals = removals.get("removals")
        return {
            "question": question,
            "status": status,
            "error": None if status == 200 else data.get("detail", data),
            "answer": answer,
            "session_id": data.get("session_id"),
            "tool_calls": data.get("tool_calls") or [],
            "actions": data.get("actions") or [],
            "raw_answer": raw,
            "removals": removals,
            "extra": {k: v for k, v in data.items() if k not in KNOWN_KEYS and k not in RAW_KEYS and k not in REMOVAL_KEYS},
        }
