# Documentation Agent

A PydanticAI agent that answers questions about the [Evidently](https://github.com/evidentlyai/docs) documentation with RAG. It comes with a Streamlit chat UI, Logfire tracing and an evaluation pipeline.

This is the AI Engineering Buildcamp code as of the end of module 6 (evaluation).

## Requirements

- Python 3.13
- [uv](https://docs.astral.sh/uv/)
- An OpenAI API key (the agent uses `gpt-4o-mini`)
- A Logfire write token

## Setup

Install the dependencies:

```bash
uv sync
```

Create a `.env` file in the project root:

```bash
OPENAI_API_KEY=sk-...
LOGFIRE_TOKEN=...
# only needed for notebooks/logfire_data_export.ipynb
LOGFIRE_READ_TOKEN=...
```

`app.py` calls `logfire.configure()` at startup. Without `LOGFIRE_TOKEN` (or a local `logfire auth` login) it fails with "You are not logged into Logfire".

## Running

### Streamlit chat UI

```bash
make streamlit
# or
uv run streamlit run app.py
```

Then open http://localhost:8501.

To make it reachable from other machines (for example on a server):

```bash
uv run streamlit run app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
```

### Command-line chat

```bash
make run
# or
uv run python main.py
```

Type `stop` to exit.


### Docker

```
docker build -t buildcamp-app .

docker run -t --rm \
    -p 8501:8501 \
    -e OPENAI_API_KEY=${OPENAI_API_KEY} \
    -e LOGFIRE_TOKEN=${LOGFIRE_TOKEN} \
    buildcamp-app
```

Or `make docker-run`, which reads the keys from `.env`.

### Google Cloud Run

The app runs as the `buildcamp-app` service in project `dtcdev-click`, region `europe-west3`:
https://buildcamp-app-685623962041.europe-west3.run.app

Full setup, IAM permissions and exact commands: [_docs/deployment.md](_docs/deployment.md).

To ship a new version:

```
make deploy
```

This builds the image locally, pushes it to Artifact Registry and rolls out a new revision. The service keeps its settings and env vars between revisions.

The first deploy created the service with:

```
gcloud run deploy buildcamp-app \
    --image europe-west3-docker.pkg.dev/dtcdev-click/cloud-run-source-deploy/buildcamp-app:v1 \
    --region europe-west3 --port 8501 --memory 1Gi --cpu 1 \
    --max-instances 1 --session-affinity --timeout 3600 \
    --allow-unauthenticated \
    --set-env-vars OPENAI_API_KEY=...,LOGFIRE_TOKEN=...
```

Streamlit needs WebSockets and keeps sessions in memory, so the service uses session affinity and a 60-minute request timeout. The URL is public, and `--max-instances 1` caps OpenAI spend. The container's disk does not persist, so each new instance rebuilds the docs index on its first request.

### First run

On the first start the agent downloads the Evidently docs from GitHub, builds a search index and saves it to `.cache/documentation_tools.pkl`. Later starts load the cache. To rebuild the index, delete `.cache/documentation_tools.pkl`.

## Tests

```bash
make tests        # all tests
make tests-judge  # LLM-judge tests, 4 workers in parallel
```

The tests call the OpenAI API, so they need `OPENAI_API_KEY`.

## Evaluations

See [evals/README.md](evals/README.md). In short:

```bash
# Manual (human-labeled) evaluation
uv run python -m evals.manual.run --limit 5
uv run streamlit run evals/manual/app.py

# Synthetic evaluation
uv run python -m evals.synthetic.run --limit 10
uv run streamlit run evals/synthetic/app.py
```

## Project layout

| Path | What it is |
| --- | --- |
| `doc_agent.py` | Agent config, system prompt, run helpers |
| `tools.py` | Docs download, search index, search tools |
| `models.py` | Structured output (`RAGResponse`) |
| `app.py` | Streamlit chat UI |
| `main.py` | Command-line chat |
| `cost_tracker.py` | LLM cost tracking |
| `evals/` | Manual and synthetic evaluations, LLM judges |
| `tests/` | Agent and judge tests |
| `trace_replay/` | Converts Logfire traces back into agent messages |
| `notebooks/` | Logfire data export |
