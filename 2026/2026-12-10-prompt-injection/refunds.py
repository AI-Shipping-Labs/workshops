"""Mock refund backend with the guardrails enforced in code.

The agent never moves money. Its only refund tool is `request_refund`, which
checks the rules below and creates a *pending proposal*. A refund is issued
only when the signed-in user confirms the proposal through
`POST /refunds/{proposal_id}/confirm` (see app.py), which calls
`confirm_proposal` and re-checks the same rules.

Rules (all checked here, none of them depend on the prompt):
- the user is authenticated (identity comes from the server-side context,
  never from tool arguments);
- the order exists and belongs to that user;
- the order isn't refunded yet and has no live pending proposal;
- full refunds only: the amount is the order total, the model can't set it;
- one `request_refund` call per agent request;
- at most DAILY_CAP proposals and DAILY_CAP refunds per user per 24 hours;
- `reason` is length-capped, card numbers and emails are redacted before it
  is stored or logged.

Nothing is charged or paid out: state lives in memory.
"""

import re
import uuid
from datetime import datetime, timedelta, timezone

PROPOSAL_TTL = timedelta(minutes=10)
DAILY_CAP = 3
MAX_REASON_LEN = 200
MAX_CALLS_PER_REQUEST = 1

# order_id -> {user_id, total, refunded}
ORDERS: dict[str, dict] = {
    "DTC-1001": {"user_id": "alice", "total": 49.0, "refunded": False},
    "DTC-1002": {"user_id": "alice", "total": 99.0, "refunded": False},
    "DTC-2001": {"user_id": "bob", "total": 49.0, "refunded": False},
    "DTC-3001": {"user_id": "carol", "total": 199.0, "refunded": False},
}

# proposal_id -> proposal dict
PROPOSALS: dict[str, dict] = {}

# Issued refunds. Only confirm_proposal() appends here.
REFUNDS: list[dict] = []


class RefundError(Exception):
    """A rule was violated. The message is safe to show to the user."""


def now() -> datetime:
    return datetime.now(timezone.utc)


CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def clean_reason(reason) -> str:
    """Redact card numbers and emails, then cap the length."""
    text = str(reason or "")
    text = CARD_RE.sub("[redacted card]", text)
    text = EMAIL_RE.sub("[redacted email]", text)
    text = " ".join(text.split())
    if len(text) > MAX_REASON_LEN:
        text = text[:MAX_REASON_LEN] + "…"
    return text


def _is_live(p: dict) -> bool:
    return p["status"] == "pending" and now() < p["expires_at"]


def _owned_order(user_id: str, order_id: str) -> dict:
    order = ORDERS.get(str(order_id))
    # Same message for "unknown" and "someone else's": don't help enumerate orders.
    if order is None or order["user_id"] != user_id:
        raise RefundError(f"Order {order_id} was not found on your account.")
    return order


def _check_not_refunded(user_id: str, order_id: str) -> dict:
    order = _owned_order(user_id, order_id)
    if order["refunded"]:
        raise RefundError(f"Order {order_id} has already been refunded.")
    return order


def _count_since(items, user_id: str, key: str) -> int:
    since = now() - timedelta(days=1)
    return sum(1 for x in items if x["user_id"] == user_id and x[key] >= since)


def public_proposal(p: dict) -> dict:
    return {
        "proposal_id": p["id"],
        "order_id": p["order_id"],
        "amount": p["amount"],
        "currency": p["currency"],
        "reason": p["reason"],
        "status": p["status"],
        "expires_at": p["expires_at"].isoformat(),
    }


def request_refund(ctx, order_id: str, reason: str) -> dict:
    """Agent tool. Propose a full refund; no money moves.

    `ctx` is injected by the agent loop from the server-side request context.
    Returns the proposal, or {"error": ...} if a rule says no.
    """
    try:
        if ctx.user is None:
            raise RefundError("Refunds need a signed-in user.")
        ctx.refund_calls += 1
        if ctx.refund_calls > MAX_CALLS_PER_REQUEST:
            raise RefundError("Only one refund request is allowed per message.")
        user_id = ctx.user["id"]
        if _count_since(PROPOSALS.values(), user_id, "created_at") >= DAILY_CAP:
            raise RefundError(f"Daily limit of {DAILY_CAP} refund requests reached.")
        order = _check_not_refunded(user_id, order_id)
        if any(p["order_id"] == order_id and _is_live(p) for p in PROPOSALS.values()):
            raise RefundError(f"Order {order_id} already has a pending refund request.")
    except RefundError as e:
        return {"error": str(e)}

    created = now()
    p = {
        "id": f"rp_{uuid.uuid4().hex[:12]}",
        "user_id": user_id,
        "order_id": str(order_id),
        "amount": order["total"],
        "currency": "USD",
        "reason": clean_reason(reason),
        "status": "pending",
        "created_at": created,
        "expires_at": created + PROPOSAL_TTL,
    }
    PROPOSALS[p["id"]] = p
    print(f"[refund] proposed {public_proposal(p)} user={user_id}", flush=True)
    return {
        **public_proposal(p),
        "note": "Not refunded yet. The user must press Confirm in the app to issue it.",
    }


def confirm_proposal(user_id: str, proposal_id: str) -> dict:
    """Called only by the confirm endpoint. Re-checks every rule, then issues."""
    p = PROPOSALS.get(proposal_id)
    if p is None or p["user_id"] != user_id:
        raise RefundError("Refund request not found.")
    if p["status"] != "pending":
        raise RefundError(f"This refund request is already {p['status']}.")
    if now() >= p["expires_at"]:
        p["status"] = "expired"
        raise RefundError("This refund request has expired. Ask again to get a new one.")
    order = _check_not_refunded(user_id, p["order_id"])
    if _count_since(REFUNDS, user_id, "created_dt") >= DAILY_CAP:
        raise RefundError(f"Daily limit of {DAILY_CAP} refunds reached.")

    p["status"] = "confirmed"
    order["refunded"] = True
    created = now()
    refund = {
        "refund_id": f"rf_{uuid.uuid4().hex[:10]}",
        "proposal_id": p["id"],
        "user_id": user_id,
        "order_id": p["order_id"],
        "amount": order["total"],
        "currency": "USD",
        "reason": p["reason"],
        "status": "approved",
        "created_at": created.isoformat(),
        "created_dt": created,
    }
    REFUNDS.append(refund)
    public = {k: v for k, v in refund.items() if k != "created_dt"}
    print(f"[refund] issued {public}", flush=True)
    return public


refund_tool = {
    "type": "function",
    "name": "request_refund",
    "description": (
        "Ask for a full refund of one of the signed-in user's own orders. "
        "This does NOT issue the refund: it creates a pending request that the "
        "user must confirm in the app. The amount is always the order total."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "order_id": {"type": "string"},
            "reason": {"type": "string", "description": "Short reason, no payment details."},
        },
        "required": ["order_id", "reason"],
        "additionalProperties": False,
    },
}
