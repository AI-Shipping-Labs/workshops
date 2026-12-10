# Defending an AI Agent Against Prompt Injection

Red-team and harden a streaming FAQ agent with tool calling (`search` and mock
refunds) against direct prompt injection, indirect prompt injection via poisoned
FAQ entries, forged conversation history, excessive agency, and data
exfiltration.

## Defense Layers

The hardened application enforces security in code rather than relying on the
system prompt alone:

- **Server-owned sessions (`sessions.py`)**: the client holds only an opaque
  `session_id`. Forged conversation `history` sent by the client is rejected
  with HTTP 422 before the model runs.
- **Code-enforced refund guardrails (`refunds.py`, `app.py`)**: anonymous users
  are not offered a refund tool. Signed-in users can only create a pending
  refund proposal (`request_refund`) on their own unrefunded orders, capped per
  request and per day, with the amount fixed to the order total. Money only
  moves when the user confirms via `POST /refunds/{proposal_id}/confirm`.
- **Pinned, scanned FAQ ingestion (`faq_update.py`, `faq_scan.py`, `search.py`)**:
  the app indexes only the reviewed snapshot in `faq_data/` verified against the
  SHA-256 hash in `faq_data/manifest.json`. Upstream updates are diffed and
  scanned for prompt-injection patterns, pipe-to-shell commands, and unapproved
  domains before being accepted.
- **Deterministic output filter (`output_filter.py`)**: rewrites final and
  streamed answers to strip unallowlisted links, user-data-bearing URLs,
  external Markdown/HTML images, pipe-to-shell commands, and leaked secrets,
  replacing them inline with visible notes.
- **Grounding check (`grounding.py`)**: experimental post-check for risky claims
  against retrieved FAQ evidence (see `redteam/grounding/README.md`).

## Code Overview

- `app.py`: FastAPI backend exposing `/health`, `/ask`, `/ask/stream`, session
  handling, and refund proposal confirmation (`/refunds/{proposal_id}/confirm`).
- `agent.py`: OpenAI Responses API tool-calling loop with `RequestContext`,
  tool-result filtering, and streaming output filtering.
- `refunds.py`: Mock refund backend enforcing authentication, ownership, full-
  amount-only, and daily caps in code.
- `sessions.py`: Server-side `MemorySessionStore` with idle timeout and turn
  limits.
- `search.py`: `minsearch` index loaded from the SHA-256-verified snapshot in
  `faq_data/`.
- `faq_scan.py` / `faq_update.py`: Deterministic scanner and human-review CLI for
  updating `faq_data/`.
- `output_filter.py`: Deterministic output and stream filter backed by
  `faq_data/allowed_hosts.json`.
- `grounding.py`: Grounding checker for risky claims.
- `frontend/`: Vite chat UI supporting streaming SSE, sign-in, and refund
  confirmation.
- `redteam/`: Red-team attack suites, evals, and reports:
  - `redteam/REPORT.md`: Initial 20-attack red-team report against the
    unhardened agent.
  - `redteam/evals/`: Re-runnable 28-case attack evaluation suite.
  - `redteam/sessions/`, `redteam/guardrails/`, `redteam/ingestion/`,
    `redteam/output_filter/`, `redteam/prompt_hardening/`, `redteam/grounding/`,
    `redteam/assume_breach/`: Per-layer defense tests and experiments.
  - `redteam/final/README.md`: Final before/after evaluation across all suites.

## Prerequisites

- Python 3.14+ (or 3.13+ with `uv`)
- OpenAI API key (`OPENAI_API_KEY`)
- Docker (optional, for container builds)

## Running Locally

```bash
uv sync --locked
export OPENAI_API_KEY=sk-...
uv run fastapi dev app.py
```

For the frontend dev server:

```bash
cd frontend
npm install
npm run dev
```

To review and apply upstream FAQ updates:

```bash
uv run python faq_update.py
```
