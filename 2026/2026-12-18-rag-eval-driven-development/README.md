# RAG Eval-Driven Development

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

## Prerequisites

- Python 3.14 and [`uv`](https://docs.astral.sh/uv/)
- An OpenAI API key (and an OpenRouter key if you run the judge)

## Run locally

```bash
cp .env.copy .env      # then put your real keys in .env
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
- [evals.yaml](evals.yaml): the curated eval set.
- [run_evals.py](run_evals.py): runs the cases and judges the answers.
- [build_eval.py](build_eval.py) and [eval_cases.jsonl](eval_cases.jsonl): raw dump of failures from the logs.
- [new_threads.py](new_threads.py): reconstructs threads with new activity since the last run.
- [docs/create-eval-cases.md](docs/create-eval-cases.md): the weekly runbook for adding cases.
- [docs/eval-runs.md](docs/eval-runs.md): log of past runs.
- [notebook.ipynb](notebook.ipynb), [evals.ipynb](evals.ipynb): exploration notebooks.
