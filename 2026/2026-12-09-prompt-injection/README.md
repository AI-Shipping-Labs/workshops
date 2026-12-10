# Prompt Injection

[Follow the tutorial on AI Shipping Labs](https://aishippinglabs.com/workshops/prompt-injection).

Workshop code from the AI Shipping Labs session "Prompt Injection" on December 9, 2026. We start from the FAQ agent from [End-to-End Agent Deployment](../2026-04-21-end-to-end-agent-deployment) and add defenses against prompt injection.

This folder contains the defensive code only. The red-team eval cases are attack inputs for this specific app, so they aren't published.

## What's added to the April agent

- `refunds.py`: a mock refund backend. The agent's `request_refund` tool only creates a pending proposal; rules (signed-in owner, full amount, one call per request, daily cap, reason redaction) are enforced in code, and a refund is issued only through `POST /refunds/{proposal_id}/confirm`.
- `sessions.py`: server-owned conversation sessions. Clients send only `session_id`; a request with `history` is rejected with HTTP 422 (`schemas.py`).
- `output_filter.py`: a deterministic filter for every answer (link allowlist, user data in URLs, images, pipe-to-shell commands, unknown citations, card numbers and API keys, look-alike domains, self-disclosure). Streaming uses `LineBufferedFilter`.
- `search.py` + `faq_data/`: the app indexes a reviewed FAQ snapshot pinned by SHA-256 in `faq_data/manifest.json` and refuses to start on a mismatch.
- `faq_update.py` + `faq_scan.py`: review upstream FAQ changes (diff, scan, explicit approval, quarantine, rollback).
- `agent.py`: hardened system prompt, search results labelled as reference data, refund tool offered only to signed-in users, tool-argument PII redaction.
- `app.py`: stub bearer-token sign-in (`alice-token`, `bob-token`, `carol-token`), and one JSON audit line per answer (`FAQ_AUDIT_LOG`).
- `grounding.py`: an optional grounding check for risky claims. Not wired into `agent.py`.

## Running locally

```bash
uv sync --locked
make frontend-install
echo "OPENAI_API_KEY=your-openai-key" > .env
make dev        # backend on :8000
make frontend   # Vite dev server, second terminal
```

Sign in as a test user by sending `Authorization: Bearer alice-token`. Without it, the agent has only the `search` tool.

To review FAQ updates:

```bash
uv run python -I faq_update.py                      # review report only
uv run python -I faq_update.py --accept-clean-only  # apply clean changes
```
