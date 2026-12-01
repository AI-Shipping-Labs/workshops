.PHONY: tests run streamlit docker-build docker-run deploy

run:
	uv run python main.py

streamlit:
	uv run streamlit run app.py

tests:
	uv run pytest

tests-judge:
	uv run pytest tests/test_judge.py -n 4

docker-build:
	docker build -t buildcamp-app .

docker-run: docker-build
	docker run -it --rm -p 8501:8501 --env-file .env buildcamp-app

IMAGE := europe-west3-docker.pkg.dev/dtcdev-click/cloud-run-source-deploy/buildcamp-app
TAG := $(shell date +%Y%m%d-%H%M%S)

# Build locally, push to Artifact Registry, roll out a new Cloud Run revision.
# Env vars (OPENAI_API_KEY, LOGFIRE_TOKEN) are kept from the previous revision.
deploy:
	docker build -t $(IMAGE):$(TAG) .
	gcloud auth print-access-token | docker login -u oauth2accesstoken --password-stdin https://europe-west3-docker.pkg.dev
	docker push $(IMAGE):$(TAG)
	gcloud run deploy buildcamp-app --image $(IMAGE):$(TAG) --region europe-west3 --quiet
