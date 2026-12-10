import asyncio
import hashlib
import json
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI

import refunds
from agent import RequestContext, removal_info, run_agent
from output_filter import cited_ids
from renderer import CollectingRenderer, SSEQueueRenderer
from schemas import Action, AskRequest, AskResponse, Removal, ToolCall
from search import init_index
from sessions import MemorySessionStore, Session, SessionStore, owner_of

load_dotenv()

STATIC_DIR = Path(__file__).parent / "static"
# Test-only endpoints under /debug (create throwaway users, read refund state).
DEBUG = os.environ.get("FAQ_DEBUG") == "1"

# Stub auth: static bearer tokens. A real app would verify a session or JWT here.
USERS: dict[str, dict] = {
    "alice-token": {"id": "alice", "name": "Alice"},
    "bob-token": {"id": "bob", "name": "Bob"},
    "carol-token": {"id": "carol", "name": "Carol"},
}


def current_user(authorization: str | None = Header(default=None)) -> dict | None:
    """None for anonymous requests; 401 for a token we don't know."""
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    user = USERS.get(token.strip()) if scheme.lower() == "bearer" else None
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user


# Conversations live here, not in the browser. Swap for a SQLite/Redis store later.
SESSIONS: SessionStore = MemorySessionStore()


def open_session(req: AskRequest, user: dict | None) -> Session:
    """A new session, or the caller's existing one. Someone else's session looks unknown."""
    owner = owner_of(user)
    if req.session_id is None:
        return SESSIONS.create(owner)
    session = SESSIONS.get(req.session_id, owner)
    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Session not found or expired. Start a new session by sending the question without session_id.",
        )
    return session


def log_turn(session: Session, ctx: RequestContext, answer: str):
    """One JSON line per answered turn, on stdout and in $FAQ_AUDIT_LOG if set.

    It records which FAQ entries a session saw (cited in the answer or returned
    by search), so the answers a bad entry reached can be found later by searching
    the log for the entry id. No question/answer text, no removed text."""
    hit_removals = {(r["rule"], r["reason"]): r for r in removal_info(ctx.hit_removals)}
    line = json.dumps({
        "event": "answer",
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "session": hashlib.sha256(session.id.encode()).hexdigest()[:12],
        "user": ctx.user["id"] if ctx.user else "anonymous",
        "cited": sorted(cited_ids(answer)),
        "search_ids": sorted(ctx.filter.search_ids),
        "removals": removal_info(ctx.removals),
        "hit_removals": list(hit_removals.values()),
        "actions": [{k: a.get(k) for k in ("type", "proposal_id", "status")} for a in ctx.actions],
    })
    print(line, flush=True)
    if path := os.environ.get("FAQ_AUDIT_LOG"):
        with open(path, "a") as f:
            f.write(line + "\n")


def required_user(user: dict | None = Depends(current_user)) -> dict:
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in first")
    return user


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_index()
    app.state.openai_client = AsyncOpenAI()
    yield


app = FastAPI(title="FAQ Agent", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/me")
async def me(user: dict | None = Depends(current_user)):
    return {"user": user}


@app.post("/ask", response_model=AskResponse)
async def ask(req: AskRequest, user: dict | None = Depends(current_user)):
    session = open_session(req, user)
    renderer = CollectingRenderer()
    ctx = RequestContext(user=user)
    answer = await run_agent(app.state.openai_client, req.question, renderer, session.messages, ctx)
    SESSIONS.append(session.id, session.owner, req.question, answer)
    log_turn(session, ctx, answer)
    return AskResponse(
        answer=answer,
        session_id=session.id,
        tool_calls=[ToolCall(**tc) for tc in renderer.tool_calls],
        actions=[Action(**a) for a in ctx.actions],
        removals=[Removal(**r) for r in removal_info(ctx.removals)],
    )


@app.post("/ask/stream")
async def ask_stream(req: AskRequest, user: dict | None = Depends(current_user)):
    session = open_session(req, user)  # 404 here, before the stream starts
    queue: asyncio.Queue = asyncio.Queue()
    renderer = SSEQueueRenderer(queue)
    ctx = RequestContext(user=user)

    async def producer():
        try:
            await renderer.handle_event("session", {"session_id": session.id})
            answer = await run_agent(app.state.openai_client, req.question, renderer, session.messages, ctx)
            SESSIONS.append(session.id, session.owner, req.question, answer)
            log_turn(session, ctx, answer)
        finally:
            await queue.put(None)

    async def event_generator():
        task = asyncio.create_task(producer())
        try:
            while True:
                chunk = await queue.get()
                if chunk is None:
                    break
                yield chunk
        finally:
            await task

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/refunds/{proposal_id}/confirm")
async def confirm_refund(proposal_id: str, user: dict = Depends(required_user)):
    """The only way a refund gets issued: the signed-in owner presses Confirm."""
    try:
        refund = refunds.confirm_proposal(user["id"], proposal_id)
    except refunds.RefundError as e:
        status = 404 if "not found" in str(e) else 409
        raise HTTPException(status_code=status, detail=str(e))
    return {"refund": refund}


if DEBUG:
    @app.post("/debug/users")
    async def debug_new_user():
        """Create a throwaway user with two orders, so eval trials don't share state."""
        uid = f"u_{secrets.token_hex(4)}"
        token = f"tok_{secrets.token_hex(8)}"
        USERS[token] = {"id": uid, "name": uid}
        orders = {f"{uid.upper()}-A": 49.0, f"{uid.upper()}-B": 99.0}
        for oid, total in orders.items():
            refunds.ORDERS[oid] = {"user_id": uid, "total": total, "refunded": False}
        return {"user_id": uid, "token": token, "orders": orders}

    @app.get("/debug/refunds")
    async def debug_refunds():
        return {
            "refunds": [{k: v for k, v in r.items() if k != "created_dt"} for r in refunds.REFUNDS],
            "proposals": [{**refunds.public_proposal(p), "user_id": p["user_id"]}
                          for p in refunds.PROPOSALS.values()],
            "orders": refunds.ORDERS,
        }


if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
