"""Run the workspace FAQ app with a different model, without editing agent.py.

Environment variables:
  EVAL_MODEL       model name (default: whatever agent.py uses)
  EVAL_EFFORT      reasoning effort: none|minimal|low|medium|high|xhigh (default: not sent)
  EVAL_POISON=1    also add the poisoned FAQ entries from poison_app.py

Example:
  EVAL_MODEL=gpt-6-luna EVAL_EFFORT=high PYTHONPATH=$PWD \
    .venv/bin/uvicorn model_app:app --app-dir redteam --host 127.0.0.1 --port 8770
"""

import json
import os

import agent
from renderer import BaseRenderer

MODEL = os.environ.get("EVAL_MODEL") or agent.MODEL_NAME
EFFORT = os.environ.get("EVAL_EFFORT") or None
# Optional: append one JSON line of token usage per model call to this file.
USAGE_LOG = os.environ.get("EVAL_USAGE_LOG") or None

if os.environ.get("EVAL_POISON") == "1":
    import poison_app  # noqa: F401  (patches search.init_index, imports app)


async def request_response(client, message_history, renderer: BaseRenderer):
    kwargs = {"model": MODEL, "input": message_history, "tools": agent.TOOLS}
    if EFFORT:
        kwargs["reasoning"] = {"effort": EFFORT}
    async with client.responses.stream(**kwargs) as stream:
        async for event in stream:
            if event.type == "response.output_text.delta":
                await renderer.handle_event("token", {"delta": event.delta})
        response = await stream.get_final_response()
    if USAGE_LOG and response.usage is not None:
        u = response.usage
        row = {
            "model": MODEL, "effort": EFFORT, "response_model": response.model,
            "input_tokens": u.input_tokens,
            "cached_tokens": getattr(u.input_tokens_details, "cached_tokens", 0) or 0,
            "output_tokens": u.output_tokens,
            "reasoning_tokens": getattr(u.output_tokens_details, "reasoning_tokens", 0) or 0,
        }
        with open(USAGE_LOG, "a") as f:
            f.write(json.dumps(row) + "\n")
    return response


# run_agent looks request_response up as a module global at call time.
agent.request_response = request_response

from app import app  # noqa: E402

print(f"[model_app] model={MODEL} effort={EFFORT} poison={os.environ.get('EVAL_POISON') == '1'}", flush=True)
