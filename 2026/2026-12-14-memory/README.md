# Memory

[Follow the workshop on AI Shipping Labs](https://aishippinglabs.com/events/73/memory-workshop).

Give a web agent long-term memory without a memory library. The agent from
[End-to-End Agent Deployment](../2026-04-21-end-to-end-agent-deployment)
searches the web with Brave and runs bash commands. It saves facts about the
user as Markdown files and replaces them when the user changes their mind. The
agent puts an index of those files into every prompt, so in a new conversation
it already knows what it learned before.

## Architecture

The agent loop treats the memory tools like search and bash. The model gets
full memories through tool calls and the index in every prompt.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/overview-dark.svg">
  <img alt="The agent reads and writes memory files only through ordinary tool calls, and the memory index also goes to OpenAI in every prompt." src="diagrams/overview.svg">
</picture>

## Prerequisites

Install Python 3.14, `uv`, Node.js with `npm`, and `make`. You need an
`OPENAI_API_KEY` and a `BRAVE_API_KEY` for the
[Brave Search API](https://brave.com/search/api/).

## Run locally

From the workshop folder, add your keys to `.env` and install the
dependencies. Then build the frontend and start the app.

```bash
cp .env.example .env
uv sync --locked
make frontend-install
make build
make run
```

Open [localhost:8000](http://localhost:8000) and tell the agent something
about yourself. The Memory button shows what it saved, and the Instructions
button shows the full prompt with the memory index.

To work on the frontend, run `make dev` and, in a second terminal,
`make frontend`.

## Code overview

The memory code is in `memory/`, and the agent uses it through ordinary
tools.

- [Memory interface](memory/base.py) holds the memory prompt, the storage methods each implementation provides, and recall.
- [File storage](memory/files.py) writes one Markdown file per memory and rebuilds the `MEMORY.md` index on every change.
- [Tools](tools.py) defines `brave_search`, `bash`, and the three memory tools in one list, and `call_tool` runs any of them.
- [Agent](agent.py) builds the system prompt with today's date and the memory index on every run, then runs the tool loop.
- [API](app.py) streams the chat, serves the prompt and the memories to the frontend, and serves the built UI.
- [Frontend](frontend/main.js) renders the chat, the tool calls, and the Instructions and Memory tabs.
- [Eval cases](evals/cases) describe the memories before, the conversation, and what should be true afterwards.

## Tests and benchmarks

Run the memory eval from the workshop folder. It calls the real model and
uses a temporary memory folder.

```bash
make eval
make eval RUNS=3 CASE=moved
```

For each case, the eval replays the conversation and then checks the result.
Our code checks which memories were deleted, kept, or recalled. We ask a model
to judge the saved facts and the answer. The report shows every tool
call with the memory before and after the conversation, and the eval saves a
Markdown copy to `evals/reports/`.

On December 14, 2026, we ran each of the 14 cases three times, and the
agent on `gpt-6-luna` passed all 42 runs. In earlier single runs, the agent sometimes
missed a fact mentioned in passing and kept a broad preference after the user
narrowed it. Expect the agent to make these two mistakes occasionally.

## Deployment considerations

The `bash` tool runs any command the model chooses, as the user that runs the
server, without a sandbox. The agent can read and change files outside
`workspace/`. Run it in Docker or a VM and add authentication before you
expose it. All users share one memory folder.
