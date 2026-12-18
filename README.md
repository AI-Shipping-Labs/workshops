# AI Shipping Labs Workshops

Browse the AI Shipping Labs workshops below. Select a title to open its code
and setup instructions, or use the workshop page link for session materials.

Use the [workshop README template](templates/workshop-readme.md) when adding a
workshop folder and its index entry.

## [End-to-End Agent Deployment](2026/2026-04-21-end-to-end-agent-deployment)

April 21, 2026 · [Workshop page](https://aishippinglabs.com/workshops/end-to-end-agent-deployment)

Build a deployable FAQ agent from the model call to the browser. You write a
tool-calling agent loop and stream its tokens over Server-Sent Events. You also
serve a small chat UI and package the finished app in Docker.

Tech: Python · FastAPI · OpenAI Responses API · `minsearch` · Pydantic · Vite ·
Server-Sent Events · Docker · `uv` · Railway

## [Lambda Agent Deployment](2026/2026-05-05-lambda-agent-deployment)

May 5, 2026 · [Workshop page](https://aishippinglabs.com/workshops/lambda-agent-deployment)

Take the streaming FAQ agent to AWS Lambda without creating separate frontend
and backend deployments. You package both in one container and implement the
Lambda runtime integration. You then test the container with the Runtime
Interface Emulator and deploy a Function URL.

Tech: Python · OpenAI Responses API · `minsearch` · Vite · AWS Lambda · Lambda
Function URLs · SAM · CloudFormation · ECR · Docker · Server-Sent Events

## [Investment Coach Bot](2026/2026-05-19-home-assignment-investment-coach-bot)

May 19, 2026 · [Workshop page](https://aishippinglabs.com/workshops/home-assignment-investment-coach-bot)

Build a public-company research assistant around free SEC EDGAR data. The agent
looks up tickers, XBRL company facts, filing metadata, and filing text. It
returns a concise research summary without crossing into personalized financial
advice. You can use it from a CLI or Telegram and evaluate saved scenarios.

Tech: Python · PydanticAI · OpenAI · SEC EDGAR · XBRL · Telegram Bot API ·
Pydantic · `uv` · pytest · CSV-based evaluations

## [Serving Open-Source Models with vLLM and RunPod](2026/2026-06-02-vllm-runpod)

June 2, 2026 · [Workshop page](https://aishippinglabs.com/workshops/serving-open-models-vllm-runpod)

Deploy an open-source quantized reasoning model on a rented GPU. You expose it
through an OpenAI-compatible API and verify GPU access. You also configure vLLM
tool calling, persist the Hugging Face model cache, and connect an FAQ agent.

Tech: Python · vLLM · RunPod · NVIDIA GPUs · CUDA · Hugging Face ·
DeepSeek-R1-Distill-Qwen-14B-AWQ · OpenAI-compatible APIs · `runpodctl` · `uv`

## [Deploying Vector Search with SQLite](2026/2026-06-09-vector-search-sqlite)

June 9, 2026 · [Workshop page](https://aishippinglabs.com/workshops/vector-search-sqlite)

Replace an in-memory keyword index with persistent semantic search in a SQLite
file. You generate embeddings locally with ONNX and build an approximate vector
index. Turso stores the index while an embedded local replica serves searches.

Tech: Python · FastAPI · OpenAI · SQLite · `sqlitesearch` · LSH · ONNX Runtime ·
MiniLM embeddings · Turso · libSQL · `uv`

## [Cloudflare AI Agent Architecture Comparison](2026/2026-06-17-cloudflare-workers-vectorize-agent)

June 17, 2026 · [Workshop page](https://aishippinglabs.com/workshops/cloudflare-workers-vectorize-agent)

Run a retrieval agent on Cloudflare and compare the available architectures. In
the main track, you deploy the UI and API as a TypeScript Worker. Workers AI
generates embeddings and answers while Cloudflare Vectorize handles semantic
search. In the other tracks, you try a Python Worker and a hybrid service split.

Tech: TypeScript · Cloudflare Workers · Workers AI · Vectorize · Wrangler ·
streaming tool calls · Python Workers · Node.js

## [Vercel FAQ Agent](2026/2026-06-25-vercel-faq-agent)

June 25, 2026 · [Workshop page](https://aishippinglabs.com/workshops/vercel-faq-agent)

Build and deploy the same FAQ product through progressive options. You start
with in-memory text search and add durable agent sessions with Eve. Next, you
switch retrieval to Upstash Vector. Finally, you replace the TypeScript backend
with Python and FastAPI.

Tech: Next.js · TypeScript · Vercel · Vercel AI SDK 6 · AI Gateway · Eve ·
MiniSearch · Upstash Vector · Python · FastAPI · OpenAI Responses API

## [Saving Money with Batch and Flex](2026/2026-07-03-saving-money-with-batch-and-flex)

July 3, 2026 · [Workshop page](https://aishippinglabs.com/workshops/eval-framework-batch-flex)

Measure and reduce the model cost of an FAQ-agent evaluation pipeline. You
generate synthetic questions, run agent evaluations, and judge the answers.
You then move independent offline calls to the Batch API and compare standard
requests with Flex processing and prompt caching.

Tech: Python · OpenAI Responses API · Batch API · Flex processing · prompt
caching · structured outputs · LLM-as-a-judge evaluations · `uv`

## [AI CV Pipeline](2026/2026-07-08-ai-cv-pipeline)

July 8, 2026 · [Workshop page](https://aishippinglabs.com/workshops/tailor-cv-ai-engineering)

Turn structured CV data into focused and ATS-friendly resumes. You keep one YAML
source, select role-specific variants, and render print-ready HTML. A headless
browser creates the PDFs, so you don't need to maintain several documents.

Tech: Python · YAML · PyYAML · `uv` scripts · semantic HTML · CSS · headless
Chromium · PDF generation

## [NVC Voice Coach with ElevenLabs](2026/2026-07-22-nvc-voice-coach)

July 22, 2026 · [Workshop page](https://aishippinglabs.com/events/43/ai-voice-coach-elevenlabs)

Build a natural voice coach for preparing difficult conversations with
Nonviolent Communication. You configure an ElevenLabs agent and stream private
voice sessions with interruption support. The web app shows a live transcript,
switches voices, tracks session costs, and deletes sensitive conversations.

Tech: TypeScript · Next.js 16 · React 19 · ElevenLabs ElevenAgents · streaming
WebSockets · browser audio · Playwright · ESLint

## [Using Jev for LLM Evaluations](2026/2026-09-22-using-jev-for-llm-evaluations)

September 22, 2026 · [Workshop page](https://aishippinglabs.com/events/66/jev-for-llm-evaluations)

Judge an FAQ agent's evaluation runs with three LLM judges over the same
three good/bad checks: an OpenAI structured-output baseline, Jev through
OpenRouter's decisions API, and Laya running locally. You compare scores and
costs across judges — including a 57× cost difference on the sample run — and
see where cheap typed-decision judges fit an eval pipeline.

Tech: Python · LLM-as-a-judge evaluations · Jev · OpenRouter decisions API ·
Laya · OpenAI Responses API · structured outputs · `uv`

## [Tracing a FAQ Agent with Langfuse](2026/2026-11-04-langfuse-tracing)

November 4, 2026 · [Workshop page](https://aishippinglabs.com/events/67/aishl-workshop-tracing)

Add Langfuse tracing to a FAQ agent and view model calls, search results,
token usage and cost. Use OpenCode to add tracing to the application, then review
answers in a human annotation queue before adding them to an evaluation dataset.

Tech: Python · FastAPI · OpenAI · Langfuse · OpenTelemetry · OpenCode · `uv`

## [Evals in CI](2026/2026-11-24-evals-in-ci)

November 24, 2026 · [Workshop page](https://aishippinglabs.com/events/69/aishl-workshop-evals-in-ci)

Run an FAQ agent and its judges against a baseline and a feature branch in GitHub
Actions. Trigger paid evaluations with a pull request label and compare quality
and API cost before merging. Keep ordinary pytest checks separate from the
label-triggered evaluation runs.

Tech: Python · pytest · GitHub Actions · OpenAI Responses API · minsearch · uv

## [Deploying an AI Agent with Docker, Cloud Run, and GitHub Actions](2026/2026-12-01-deploying-ai-agent-cloud-run)

December 1, 2026 · [Workshop page](https://aishippinglabs.com/events/78/deploying-the-evaluation-project-workshop)

Containerize a PydanticAI documentation agent with a Streamlit UI, deploy it to
Google Cloud Run through Artifact Registry, and automate test-gated rollouts
with GitHub Actions and Workload Identity Federation.

Tech: Python · PydanticAI · Streamlit · Docker · Google Cloud Run · Artifact Registry ·
GitHub Actions · Workload Identity Federation · Logfire · pytest · `uv`

## [Prompt Injection](2026/2026-12-09-prompt-injection)

December 9, 2026 · [Workshop page](https://aishippinglabs.com/events/72/prompt-injection-workshop)

Add layered defenses to a FastAPI FAQ agent. Keep conversation history on the
server, review the FAQ snapshot, filter outgoing answers, and require
confirmation for refunds.

Tech: Python · FastAPI · OpenAI Responses API · minsearch · Vite · `uv`

## [Building a CPU-Only PII Anonymization Pipeline with a Coding Agent](2026/2026-12-10-pii-anonymization-pipeline)

December 10, 2026 · [Workshop page](https://aishippinglabs.com/events/71/freestyle-workshop-december-7-2026)

Build and benchmark a CPU-only German PII anonymization pipeline for a
behavioral-therapy chatbot that redacts personal data before calling OpenAI and
swaps placeholders back transparently during streaming. Compare Presidio+spaCy,
GLiNER multi-PII, and Piiranha on German STT therapy transcripts, stress-test
edge cases, and test that placeholders stay consistent across turns.

Tech: Python · GLiNER · Microsoft Presidio · spaCy · German Regex · PyTorch CPU ·
pytest · `uv` · GDPR / BDSG

## [Memory](2026/2026-12-14-memory)

December 14, 2026 · [Workshop page](https://aishippinglabs.com/events/73/memory-workshop)

Give a web agent long-term memory without a memory library. The agent saves
facts about the user as Markdown files and puts an index of them in every
prompt. When the user changes their mind, it replaces the old memory. A YAML
eval replays conversations and checks what the agent remembered.

Tech: Python · FastAPI · OpenAI Responses API · Brave Search API · Vite ·
Server-Sent Events · Docker · `uv`

## [UX and Usability Testing for AI Applications](2026/2026-12-17-ux-usability-testing-ai-applications)

December 17, 2026 · [Workshop page](https://aishippinglabs.com/events/80/ux-usability-testing-ai-applications-workshop)

Use InfraGym to observe how participants look up the cluster’s starting state,
review an assistant’s proposed change, and check the result. You’ll work in
a simulated Kubernetes cluster.

Tech: HTML · CSS · JavaScript · Kubernetes manifests

## [RAG Eval-Driven Development](2026/2026-12-18-rag-eval-driven-development)

December 18, 2026 · [Workshop page](https://aishippinglabs.com/workshops/rag-eval-driven-development)

Improve a course FAQ bot from real usage. Teacher corrections in the chat logs
become eval cases, and an LLM judge replays them against the RAG pipeline after
every change.

Tech: Python · FastAPI · OpenAI · `minsearch` · YAML evals · LLM-as-judge · `uv`
