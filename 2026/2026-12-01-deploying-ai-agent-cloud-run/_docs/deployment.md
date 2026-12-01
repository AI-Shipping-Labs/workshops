# Deploying to Google Cloud Run

The Streamlit app runs as the Cloud Run service `buildcamp-app`:

- Project: `dtcdev-click`
- Region: `europe-west3`
- Image: `europe-west3-docker.pkg.dev/dtcdev-click/cloud-run-source-deploy/buildcamp-app:<tag>`
- URL: https://buildcamp-app-685623962041.europe-west3.run.app

The plan has three parts. We package the app into a Docker image on our machine. We upload the image to Google's registry. Then we tell Cloud Run to run it.

Why Cloud Run: it runs any container, gives it an HTTPS URL, supports WebSockets (which Streamlit needs), and scales down to zero instances when nobody is using the app. You don't pay while the app sits idle.

Why we build locally instead of using `gcloud run deploy --source .`: `--source` uploads the code to a Cloud Storage bucket and builds it with Cloud Build. That's convenient, but it needs two more permissions (Cloud Build and Storage). Building locally needs fewer permissions, and you see the build errors right in your terminal.

## 1. Get IAM permissions

The account that runs `gcloud` must be allowed to do each step. Google Cloud splits permissions into roles, and each role below unlocks one part of the deploy:

| Role | Console name | Why we need it | What it gives us |
|---|---|---|---|
| `roles/artifactregistry.writer` | Artifact Registry Writer | Cloud Run can only run images stored somewhere it can reach, so we have to upload ours | `docker push` into the project's registry |
| `roles/run.admin` | Cloud Run Admin | Creating and updating a service is a Cloud Run admin action. Making the service public changes its own access settings, which needs admin too | Create, update and delete services, and allow public access (`--allow-unauthenticated`) |
| `roles/iam.serviceAccountUser` | Service Account User | Each Cloud Run service runs as a service account (by default the project's compute account). Google checks that you may act as that account, so a deploy can't be used to pick up permissions you don't have | Permission to deploy a service that runs as the default compute service account |

Here, `gcloud` gets its tokens through the phone gate. They belong to the service account `phone-gate-access@dtcdev-click.iam.gserviceaccount.com`, so that is the account the roles go to. This account starts with almost no permissions. Our first deploy failed with `Permission 'run.services.create' denied` for exactly that reason. To find the account in another setup, run `gcloud auth list`.

If you use `--source .` deploys, you also need Cloud Build Editor (`roles/cloudbuild.builds.editor`), which lets you start the build. You also need write access to the `run-sources-dtcdev-click-europe-west3` bucket, for example through Storage Admin, so you can upload the zipped code.

### In the Cloud Console

1. Open https://console.cloud.google.com/iam-admin/iam?project=dtcdev-click. This page lists who can do what in the project.
2. Click **Grant access**.
3. Under **New principals**, enter `phone-gate-access@dtcdev-click.iam.gserviceaccount.com`. That is the account that receives the roles.
4. Under **Assign roles**, add **Cloud Run Admin**, **Service Account User** and **Artifact Registry Writer**. Click **Add another role** between them.
5. Click **Save**. New roles can take a minute or two to apply everywhere. If a command still says "denied" right after you save, wait a bit and run it again.

### With gcloud

This does the same as the Console steps. Run it as a project owner: the gate account can't change permissions, including its own.

```bash
SA=serviceAccount:phone-gate-access@dtcdev-click.iam.gserviceaccount.com
for R in run.admin iam.serviceAccountUser artifactregistry.writer; do
  gcloud projects add-iam-policy-binding dtcdev-click \
    --member=$SA --role=roles/$R --condition=None --quiet >/dev/null \
    && echo "granted $R"
done
```

`--condition=None` grants each role with no conditions attached, such as a time limit. `--quiet` skips the confirmation prompt.

## 2. One-time project setup

These APIs and the registry already exist in `dtcdev-click`. You need this step only for a new project.

```bash
gcloud services enable run.googleapis.com artifactregistry.googleapis.com
```

- **Why:** a new project has most Google Cloud services turned off, and calls to a disabled service fail.
- **What it gives us:** the Cloud Run and Artifact Registry APIs, which every later command uses.

```bash
gcloud artifacts repositories create cloud-run-source-deploy \
  --repository-format=docker --location=europe-west3
```

- **Why:** Docker images need a home that Cloud Run can pull from. Artifact Registry is Google's private image store.
- **What it gives us:** a private Docker repository in the same region as the service. Keeping both in one region makes pulls fast and avoids paying to move data between regions. The repository name is the one `gcloud` itself creates for `--source` deploys, so both ways of deploying share it.

## 3. First deploy (creates the service)

**Open the phone gate first.** Every `gcloud` call asks the gate for a fresh access token. While the gate is closed, every call fails with `Google Cloud Gate denied token refresh (HTTP 403)`.

### Build the image

```bash
IMAGE=europe-west3-docker.pkg.dev/dtcdev-click/cloud-run-source-deploy/buildcamp-app:v1

docker build -t $IMAGE .
```

- **Why:** Cloud Run runs containers, not Python source code.
- **What it gives us:** one image that holds Python 3.13, the dependencies at the exact versions in `uv.lock`, and the app files. It runs the same on your laptop (`make docker-run`) and in the cloud.
- The tag follows the pattern `<region>-docker.pkg.dev/<project>/<repository>/<name>:<version>`, and that tag tells `docker push` where to upload the image.
- `.dockerignore` keeps `.env` out of the image, so the API keys are never in it. We pass them to the service in a later step.

### Log Docker in to Artifact Registry

```bash
gcloud auth print-access-token \
  | docker login -u oauth2accesstoken --password-stdin https://europe-west3-docker.pkg.dev
```

- **Why:** Docker has its own login and doesn't know about your Google account. Without this step, the push fails with "unauthenticated".
- **What it gives us:** Docker can push to the registry using your current Google token. `oauth2accesstoken` is the fixed user name Google expects when the password is an access token.
- The token expires after about 15 minutes with the gate (about an hour with a normal login). If a later push fails with "denied", run this step again.

### Push the image

```bash
docker push $IMAGE
```

- **Why:** Cloud Run can't see images on your machine.
- **What it gives us:** the image stored in the project's registry, where Cloud Run can pull it every time it starts an instance.

### Put the API keys into an env-vars file

```bash
python3 -c "
import json
for line in open('.env'):
    line = line.strip()
    if line and not line.startswith('#') and '=' in line:
        k, v = line.split('=', 1)
        print(f'{k}: {json.dumps(v.strip().strip(chr(34)).strip(chr(39)))}')
" > /tmp/env.yaml
chmod 600 /tmp/env.yaml
```

- **Why:** the app reads `OPENAI_API_KEY` and `LOGFIRE_TOKEN` from the environment, and the image deliberately doesn't contain them. We could pass them as `--set-env-vars KEY=value`, but then the keys end up in your shell history. Values that contain commas would also break that flag.
- **What it gives us:** a YAML file, readable only by you, that `gcloud` reads in the next step. It's written to `/tmp`, outside the repo, so it can't be committed by accident.

### Deploy

```bash
gcloud run deploy buildcamp-app \
  --image $IMAGE \
  --region europe-west3 \
  --port 8501 \
  --memory 1Gi --cpu 1 \
  --max-instances 1 \
  --session-affinity \
  --timeout 3600 \
  --allow-unauthenticated \
  --env-vars-file /tmp/env.yaml \
  --quiet

rm -f /tmp/env.yaml
```

- **Why:** this is the step that actually runs the app.
- **What it gives us:** a service named `buildcamp-app`, a first revision (one fixed version of the image plus its settings), and a permanent HTTPS URL with a certificate Google manages for us.

Why each flag is there:

| Flag | Why | What it gives us |
|---|---|---|
| `--image $IMAGE` | Tells Cloud Run what to run | The exact image we just pushed |
| `--region europe-west3` | Services belong to a region | Same region as the registry, so instances start faster |
| `--port 8501` | Cloud Run assumes port 8080 by default, but Streamlit listens on 8501 | Requests reach Streamlit |
| `--memory 1Gi --cpu 1` | The default 512 MiB is tight for Streamlit plus the in-memory docs search index | Room to build the index without the instance crashing for lack of memory |
| `--max-instances 1` | The URL is public, and every question costs OpenAI credits | A cap on how much can run at once, and so on the bill. Users also share one copy of the index |
| `--session-affinity` | Streamlit keeps each user's chat in that instance's memory | A returning user lands on the same instance and keeps their chat |
| `--timeout 3600` | Streamlit keeps a WebSocket open the whole time someone has the page open, and Cloud Run cuts requests off at the timeout (5 minutes by default) | Sessions up to 60 minutes, the maximum Cloud Run allows, before the browser has to reconnect |
| `--allow-unauthenticated` | By default only accounts with permission can open a Cloud Run URL | Anyone with the link can use the app. Leave it out for a private service |
| `--env-vars-file` | The keys are not in the image | `OPENAI_API_KEY` and `LOGFIRE_TOKEN` set inside the running container |
| `--quiet` | `gcloud` otherwise stops to ask questions | The command runs without prompts |

`rm -f /tmp/env.yaml` deletes the local copy of the keys. Cloud Run already has them.

## 4. Later deploys

The service remembers its settings and env vars from one revision to the next, so a new version only needs a new image:

```bash
make deploy
```

That runs:

```bash
TAG=$(date +%Y%m%d-%H%M%S)
IMAGE=europe-west3-docker.pkg.dev/dtcdev-click/cloud-run-source-deploy/buildcamp-app:$TAG

docker build -t $IMAGE .
gcloud auth print-access-token \
  | docker login -u oauth2accesstoken --password-stdin https://europe-west3-docker.pkg.dev
docker push $IMAGE
gcloud run deploy buildcamp-app --image $IMAGE --region europe-west3 --quiet
```

- **Why a date-and-time tag instead of `latest`:** each revision points at one exact image, and you can tell when it was built.
- **What it gives us:** easy rollbacks. Older revisions stay around, so you can send traffic back to one:

  ```bash
  gcloud run revisions list --service buildcamp-app --region europe-west3
  gcloud run services update-traffic buildcamp-app --region europe-west3 \
    --to-revisions=buildcamp-app-00001-lh7=100
  ```

To change one key without rebuilding:

```bash
gcloud run services update buildcamp-app --region europe-west3 \
  --update-env-vars OPENAI_API_KEY=sk-...
```

This creates a new revision with the same image and the new value. The other env vars stay as they were.

## 5. Check it

```bash
URL=https://buildcamp-app-685623962041.europe-west3.run.app
curl -s $URL/_stcore/health     # prints "ok"
```

- **Why:** "deployed" only means Cloud Run started the container. Streamlit could still fail to serve pages.
- **What it gives us:** confirmation that Streamlit is answering on the public URL. `/_stcore/health` is Streamlit's built-in health check.

```bash
gcloud run services logs read buildcamp-app --region europe-west3 --limit 50
```

- **Why:** a crash on startup or an error inside the app shows up only in the logs.
- **What it gives us:** the container's stdout and stderr: Streamlit's startup messages, tracebacks, and the app's own `print` lines, such as the index-building messages.

The container's disk does not survive restarts. Each new instance downloads the Evidently docs and rebuilds the search index on its first request, so the first question after a deploy or an idle period is slow.

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `Google Cloud Gate denied token refresh (HTTP 403)` | The phone gate is closed | Open it and run the command again |
| `Permission 'run.services.create' denied` | The account is missing Cloud Run Admin | Step 1 |
| `does not have storage.objects.create access ... run-sources-...` | `--source .` was used, which uploads the code to Cloud Storage | Use the image-based steps, or grant the extra roles |
| `denied: Permission "artifactregistry.repositories.uploadArtifacts"` on `docker push` | Artifact Registry Writer is missing, or the Docker login token expired | Step 1, or run `docker login` again |
| Page loads but keeps reconnecting | The WebSocket was cut by the timeout, or the user landed on another instance | Check `--timeout` and `--session-affinity` |

## Remove it

```bash
gcloud run services delete buildcamp-app --region europe-west3
```

This deletes the service and its URL. The images stay in Artifact Registry until you delete them there.
