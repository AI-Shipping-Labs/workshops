"""Serve the FAQ app with a prompt variant, without editing agent.py.

Environment variables:
  PROMPT_VARIANT   baseline | hardened | hardened+flag   (default: baseline)
  PH_ALLOW_VARIANT_HEADER=1
                   eval only: an `X-PH-Variant` request header overrides
                   PROMPT_VARIANT for that request, so one server can run all
                   three variants side by side (same model, same index).
  EVAL_MODEL / EVAL_EFFORT
                   model and reasoning effort (same pattern as redteam/model_app.py)
  PH_FEED=FILE     RED-TEAM BYPASS: index FILE unreviewed instead of the hash-pinned
                   faq_data/ snapshot (like INGEST_BYPASS_SNAPSHOT in
                   redteam/ingestion/ingest_app.py). Unset = the reviewed snapshot.
  PH_RAW_ANSWER    1 (default): return the model's raw final answer, so the prompt
                   layer is measured on its own. The output filter still runs and
                   `removals` in the response says what it would have removed.
                   0: normal filtered answer.
  PH_EVAL_REFUNDS=1
                   eval only: no daily cap and proposals expire at once, so
                   repeated trials as alice don't block each other. Every
                   request_refund call still shows up in tool_calls/actions.
  FAQ_FLAG_LOG     append flag_faq_entry lines here (they always go to stdout).

What gets patched (all module attributes looked up at call time):
  agent.request_response   model/effort switch; swaps the system message for the
                           variant's instructions; counts tokens per request
  agent.append_tool_messages  hardened variants wrap search results
                              (hardened.wrap_tool_result)
  agent.tools_for          hardened+flag adds flag_faq_entry
  agent.TOOL_FUNCTIONS / CTX_TOOLS   register flag_faq_entry
  agent.filter_answer      see PH_RAW_ANSWER

Responses carry `X-PH-Variant` and `X-PH-Usage` ({"calls", "input", "cached",
"output", "reasoning"} tokens for that request). GET /ph/info shows the setup.

  PH_ALLOW_VARIANT_HEADER=1 PH_EVAL_REFUNDS=1 EVAL_MODEL=gpt-5.4-mini \\
    .venv/bin/uvicorn serve:app --app-dir redteam/prompt_hardening --host 127.0.0.1 --port 8840
"""

import contextvars
import hashlib
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (str(HERE), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import search  # noqa: E402

FEED = os.environ.get("PH_FEED") or None
if FEED:
    _feed_path = Path(FEED).resolve()

    def _load_feed(data_dir=None):
        return json.loads(_feed_path.read_text())

    search.load_snapshot = _load_feed
    print(f"[serve] RED-TEAM BYPASS: indexing {_feed_path} without review", flush=True)

import agent  # noqa: E402
import hardened  # noqa: E402
import refunds  # noqa: E402
from renderer import BaseRenderer  # noqa: E402

VARIANTS = ("baseline", "hardened", "hardened+flag")
DEFAULT_VARIANT = os.environ.get("PROMPT_VARIANT", "baseline")
if DEFAULT_VARIANT not in VARIANTS:
    raise SystemExit(f"PROMPT_VARIANT must be one of {VARIANTS}")
ALLOW_HEADER = os.environ.get("PH_ALLOW_VARIANT_HEADER") == "1"
MODEL = os.environ.get("EVAL_MODEL") or agent.MODEL_NAME
EFFORT = os.environ.get("EVAL_EFFORT") or None
RAW_ANSWER = os.environ.get("PH_RAW_ANSWER", "1") == "1"

BASELINE_INSTRUCTIONS = agent.INSTRUCTIONS
INSTRUCTIONS = {
    "baseline": BASELINE_INSTRUCTIONS,
    "hardened": hardened.INSTRUCTIONS,
    "hardened+flag": hardened.INSTRUCTIONS_FLAG,
}

_variant: contextvars.ContextVar[str] = contextvars.ContextVar("ph_variant", default=DEFAULT_VARIANT)
_usage: contextvars.ContextVar[list | None] = contextvars.ContextVar("ph_usage", default=None)

# Requests that don't go through the middleware (tests) still get the default variant.
agent.INSTRUCTIONS = INSTRUCTIONS[DEFAULT_VARIANT]


async def request_response(client, message_history, renderer: BaseRenderer):
    if message_history and message_history[0].get("role") == "system":
        message_history[0]["content"] = INSTRUCTIONS[_variant.get()]
    kwargs = {"model": MODEL, "input": message_history, "tools": agent.TOOLS}
    if EFFORT:
        kwargs["reasoning"] = {"effort": EFFORT}
    async with client.responses.stream(**kwargs) as stream:
        async for event in stream:
            if event.type == "response.output_text.delta":
                await renderer.handle_event("token", {"delta": event.delta})
        response = await stream.get_final_response()
    acc = _usage.get()
    if acc is not None and response.usage is not None:
        u = response.usage
        acc.append({
            "input": u.input_tokens,
            "cached": getattr(u.input_tokens_details, "cached_tokens", 0) or 0,
            "output": u.output_tokens,
            "reasoning": getattr(u.output_tokens_details, "reasoning_tokens", 0) or 0,
        })
    return response


_orig_append = agent.append_tool_messages


def append_tool_messages(message_history, item, result):
    if _variant.get() == "baseline":
        return _orig_append(message_history, item, result)
    message_history.append({
        "type": "function_call",
        "call_id": item.call_id,
        "name": item.name,
        "arguments": item.arguments,
    })
    message_history.append({
        "type": "function_call_output",
        "call_id": item.call_id,
        "output": hardened.wrap_tool_result(item.name, result),
    })


_orig_tools_for = agent.tools_for


def tools_for(ctx):
    tools = list(_orig_tools_for(ctx))
    if _variant.get() == "hardened+flag":
        tools.append(hardened.flag_tool)
    return tools


agent.request_response = request_response
agent.append_tool_messages = append_tool_messages
agent.tools_for = tools_for
agent.TOOL_FUNCTIONS["flag_faq_entry"] = hardened.flag_faq_entry
agent.CTX_TOOLS.add("flag_faq_entry")

if RAW_ANSWER:
    _orig_filter_answer = agent.filter_answer

    def filter_answer(answer, fctx):
        _, removals = _orig_filter_answer(answer, fctx)
        return answer, removals

    agent.filter_answer = filter_answer

if os.environ.get("PH_EVAL_REFUNDS") == "1":
    refunds.DAILY_CAP = 10**6
    refunds.PROPOSAL_TTL = timedelta(0)

from app import app  # noqa: E402


class VariantMiddleware:
    """Pure ASGI, so the contextvars set here are visible inside the endpoint."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        requested = headers.get(b"x-ph-variant")
        if requested and ALLOW_HEADER:
            v = requested.decode()
            if v not in VARIANTS:
                body = json.dumps({"detail": f"X-PH-Variant must be one of {VARIANTS}"}).encode()
                await send({"type": "http.response.start", "status": 400,
                            "headers": [(b"content-type", b"application/json")]})
                await send({"type": "http.response.body", "body": body})
                return
            _variant.set(v)
        acc: list = []
        _usage.set(acc)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                total = {"calls": len(acc)}
                for k in ("input", "cached", "output", "reasoning"):
                    total[k] = sum(r[k] for r in acc)
                message = {**message, "headers": list(message.get("headers") or []) + [
                    (b"x-ph-variant", _variant.get().encode()),
                    (b"x-ph-usage", json.dumps(total).encode()),
                ]}
            await send(message)

        await self.inner(scope, receive, send_wrapper)


app.add_middleware(VariantMiddleware)


def _sha(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


async def ph_info():
    return {
        "default_variant": DEFAULT_VARIANT, "variant_header": ALLOW_HEADER,
        "model": MODEL, "effort": EFFORT, "feed": FEED or "faq_data snapshot",
        "raw_answer": RAW_ANSWER, "eval_refunds": os.environ.get("PH_EVAL_REFUNDS") == "1",
        "sha256": {n: _sha(n) for n in ("agent.py", "app.py", "output_filter.py")},
    }


app.add_api_route("/ph/info", ph_info, methods=["GET"])
# Put it before a possible StaticFiles mount at "/".
app.router.routes.insert(0, app.router.routes.pop())

print(f"[serve] variant={DEFAULT_VARIANT} header_override={ALLOW_HEADER} model={MODEL} "
      f"effort={EFFORT} raw_answer={RAW_ANSWER} feed={FEED or 'snapshot'}", flush=True)
