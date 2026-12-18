# RAG Eval-Driven Development

[Follow the workshop on AI Shipping Labs](https://aishippinglabs.com/workshops/rag-eval-driven-development).

A FAQ chat bot for a course, built with retrieval-augmented generation, and a
loop for improving it from real usage. Students ask questions in a small web
chat. When the bot is wrong, a teacher replies in the same thread. Those
corrections are logged and turned into eval cases, so every failure you fix
stays fixed.

## Architecture

The bot answers from `faq.json`: `minsearch` retrieves the top FAQ records and
an OpenAI model writes the answer from them. Every message is appended to
`logs/events.jsonl`. A weekly runbook turns threads where a teacher corrected
the bot into new cases in `evals.yaml`. `run_evals.py` replays the cases
through `rag.py` and an LLM judge scores each answer.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/overview-dark.svg">
  <img alt="Teacher corrections in the chat logs become eval cases, and every change to the bot is replayed against all cases before it ships." src="diagrams/overview.svg">
</picture>

## Prerequisites

- Python 3.14 and [`uv`](https://docs.astral.sh/uv/)
- An `OPENAI_API_KEY` for the bot and an `OPENROUTER_API_KEY` for the judge

## Run locally

```bash
cp .env.example .env   # then put your real keys in .env
uv sync
uv run uvicorn app:app --reload
```

Open http://localhost:8000 and ask a question. Run the evals with:

```bash
uv run python run_evals.py
uv run python run_evals.py --id 89d940563b   # a single case
```

## Code overview

- [app.py](app.py): FastAPI chat app, logs every event to `logs/events.jsonl`.
- [rag.py](rag.py): retrieval over `faq.json` and answer generation.
- [faq.json](faq.json): the FAQ knowledge base.
- [faq.start.json](faq.start.json): the FAQ before the fixes, with two wrong records, for following the workshop from the start.
- [evals.yaml](evals.yaml): the curated eval set.
- [run_evals.py](run_evals.py): runs the cases and judges the answers.
- [build_eval.py](build_eval.py) and [eval_cases.jsonl](eval_cases.jsonl): raw dump of failures from the logs.
- [new_threads.py](new_threads.py): reconstructs threads with new activity since the last run.
- [docs/create-eval-cases.md](docs/create-eval-cases.md): the weekly runbook for adding cases.
- [docs/eval-runs.md](docs/eval-runs.md): log of past runs.
- [notebook.ipynb](notebook.ipynb), [evals.ipynb](evals.ipynb): exploration notebooks.

## Tests and benchmarks

Run the evals from the workshop folder. They call the real model and the judge.

```bash
uv run python run_evals.py
uv run python run_evals.py --id 89d940563b
```

Each case replays a student question through `rag.py` and the judge compares
the answer with the teacher's expected answer. On December 18, 2026, the bot on
`gpt-4o-mini` passed all 7 cases in `evals.yaml`.
