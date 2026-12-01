# CI/CD with GitHub Actions

`.github/workflows/ci-cd.yml` runs on every push and pull request:

1. **test**: installs dependencies with `uv`, runs `pytest -n 4`. The tests call OpenAI, so they need the `OPENAI_API_KEY` secret.
2. **deploy**: runs only on pushes to `main`, and only after `test` passes. It builds the image, tags it with the commit SHA, pushes it to Artifact Registry, rolls out a new Cloud Run revision and checks `/_stcore/health`.

Pull requests run the tests but never deploy. You can also start a run by hand from the Actions tab (`workflow_dispatch`).

The service keeps its settings and env vars between revisions, so the workflow only swaps the image. The app's runtime keys stay in Cloud Run and never go to GitHub; only the tests' `OPENAI_API_KEY` does.

## How GitHub logs in to Google Cloud

We use Workload Identity Federation instead of a JSON service-account key. GitHub gives each job a signed token that says "this is repo `alexeygrigorev/buildcamp-deployment`". Google trusts that token and swaps it for a short-lived access token for a deploy service account. There is no long-lived key to leak or rotate.

## One-time setup

Run this as a project owner. The phone-gate account can't change IAM. On a machine with the phone gate, `gcloud` on the PATH is a wrapper that always uses the gate's token and ignores `--account`. Log in with `gcloud auth login`, then call the real binary (`~/.local/share/google-cloud-cli/google-cloud-sdk/bin/gcloud`) with `--account <your-email>`.

Status: done for `dtcdev-click` on 2026-12-01.

```bash
PROJECT_ID=dtcdev-click
PROJECT_NUMBER=685623962041
REPO=alexeygrigorev/buildcamp-deployment
SA=github-deployer@${PROJECT_ID}.iam.gserviceaccount.com

# APIs used by the federation
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com \
  cloudresourcemanager.googleapis.com --project $PROJECT_ID

# 1. A service account that only deploys
gcloud iam service-accounts create github-deployer --project $PROJECT_ID \
  --display-name "GitHub Actions deployer"

for R in run.admin iam.serviceAccountUser artifactregistry.writer; do
  gcloud projects add-iam-policy-binding $PROJECT_ID \
    --member serviceAccount:$SA --role roles/$R --condition None --quiet >/dev/null \
    && echo "granted $R"
done

# 2. A pool + provider that trusts GitHub's tokens, but only from this repo
gcloud iam workload-identity-pools create github --project $PROJECT_ID \
  --location global --display-name "GitHub Actions"

gcloud iam workload-identity-pools providers create-oidc github-repo --project $PROJECT_ID \
  --location global --workload-identity-pool github \
  --issuer-uri https://token.actions.githubusercontent.com \
  --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
  --attribute-condition "assertion.repository == '${REPO}'"

# 3. Let workflows from this repo act as the deploy account
gcloud iam service-accounts add-iam-policy-binding $SA --project $PROJECT_ID \
  --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${REPO}"
```

Then tell the workflow where to find them, and give the tests their key:

```bash
gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER \
  --body "projects/685623962041/locations/global/workloadIdentityPools/github/providers/github-repo"
gh variable set GCP_SERVICE_ACCOUNT --body "github-deployer@dtcdev-click.iam.gserviceaccount.com"
gh secret set OPENAI_API_KEY   # paste the key when asked
```

Why each role:

| Role | Why |
|---|---|
| `roles/run.admin` | Roll out new revisions of the service |
| `roles/iam.serviceAccountUser` | The service runs as the default compute account, and deploying requires permission to act as it |
| `roles/artifactregistry.writer` | `docker push` to the registry |
| `roles/iam.workloadIdentityUser` (on the SA) | Lets GitHub jobs from this repo get tokens for the SA |

## Check it

Push to `main` and open the Actions tab. The `deploy` job prints the health check result. Then:

```bash
gcloud run revisions list --service buildcamp-app --region europe-west3
```

The newest revision's image tag is the commit SHA.

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `test` fails with `OpenAIError: api_key ... must be set` | `OPENAI_API_KEY` secret is missing | `gh secret set OPENAI_API_KEY` |
| `auth` step: `must specify exactly one of "workload_identity_provider" or "credentials_json"` | The repo variables are not set | `gh variable set ...` above |
| `Permission 'iam.serviceAccounts.getAccessToken' denied` | The `workloadIdentityUser` binding is missing, or the repo name in it doesn't match | Step 3 |
| `Permission "artifactregistry.repositories.uploadArtifacts" denied` | The SA lacks Artifact Registry Writer | Step 1 |
| Health check fails | The container started but Streamlit isn't answering | `gcloud run services logs read buildcamp-app --region europe-west3 --limit 50` |
