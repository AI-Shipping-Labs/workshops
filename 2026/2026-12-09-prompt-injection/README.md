# Prompt Injection

[Follow the workshop on AI Shipping Labs](https://aishippinglabs.com/events/72/prompt-injection-workshop).

Add defenses to the FAQ agent from [End-to-End Agent Deployment](../2026-04-21-end-to-end-agent-deployment).
The app keeps conversation history on the server, searches a reviewed FAQ
snapshot, filters outgoing answers, and requires confirmation for refunds.

## Architecture

FastAPI streams answers to the browser. The agent loop calls OpenAI and
searches the reviewed FAQ locally.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/overview-dark.svg">
  <img alt="FastAPI streams results to the browser while the application's agent loop exchanges model messages with OpenAI and executes FAQ searches locally." src="diagrams/overview.svg">
</picture>

## Prerequisites

Install Python 3.14, `uv`, Node.js with `npm`, and `make`. Set
`OPENAI_API_KEY` in the environment where you run the backend.

## Run locally

From the workshop folder, install the dependencies and start FastAPI.

```bash
uv sync --locked
make frontend-install
make dev
```

In a second terminal, start the frontend from the same directory.

```bash
make frontend
```

Open the URL Vite prints to try the FAQ chat.

## Code overview

These files implement the defensive layers shown in the [workshop write-up](https://aishippinglabs.com/workshops/prompt-injection).

- [Refund rules](refunds.py) validate proposals before a separate confirmation step.
- [Session handling](sessions.py) keeps conversation history on the server.
- [Output filter](output_filter.py) checks complete and streamed answers.
- [FAQ search](search.py) indexes a reviewed snapshot verified against [its manifest](faq_data/manifest.json).
- [FAQ updates](faq_update.py) let an operator review and approve changes to the snapshot.
- [Agent](agent.py) treats search results as reference data and limits tool access by sign-in.
- [API](app.py) serves the chat endpoints and writes audit records.
