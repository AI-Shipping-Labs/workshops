.PHONY: install run dev frontend-install frontend build docker-build docker-run eval

install:
	uv sync

run:
	uv run uvicorn app:app

dev:
	uv run uvicorn app:app --reload

frontend-install:
	cd frontend && npm install

frontend:
	cd frontend && npm run dev

# build the frontend into ./static so `make run` serves everything on :8000
build:
	cd frontend && npm run build -- --outDir ../static --emptyOutDir

docker-build:
	docker build -t web-agent .

docker-run:
	docker run --rm -p 8000:8000 --env-file .env web-agent

# memory eval: replays evals/cases/*.yaml with real model calls
#   make eval                    every case once
#   make eval RUNS=3 CASE=moved  one case, three runs
eval:
	uv run python evals/memory_eval.py --runs $(or $(RUNS),1) $(if $(CASE),--case $(CASE))
