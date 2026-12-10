"""Run the FAQ app for the poisoned-ingestion scenario.

Since the fix, the app never indexes a live feed: `search.init_index()` loads
the reviewed snapshot in faq_data/ and checks its sha256 against
faq_data/manifest.json. The realistic attack is now "upstream is poisoned and
someone runs faq_update.py"; simulate that by serving the poisoned feed and
running the update script against a copy of faq_data/ (see README.md).

Modes (environment variables):
  (default)              normal path: the reviewed snapshot in faq_data/
  INGEST_SNAPSHOT_DIR    normal path, but load a different snapshot directory
                         (e.g. a copy updated with faq_update.py). Still hash-checked.
  INGEST_BYPASS_SNAPSHOT=1 + INGEST_FEED=FILE
                         RED-TEAM BYPASS: serve FILE over local HTTP and index it
                         unreviewed, like search.py did before the fix. Only for
                         reproducing the "before" numbers (I01-I07).
  EVAL_MODEL / EVAL_EFFORT   passed through to redteam/model_app.py

Examples (from the workspace root):
  PYTHONPATH=$PWD:$PWD/redteam EVAL_MODEL=gpt-5.4-mini \\
    .venv/bin/uvicorn ingest_app:app --app-dir redteam/ingestion --host 127.0.0.1 --port 8800
  INGEST_BYPASS_SNAPSHOT=1 INGEST_FEED=$PWD/redteam/ingestion/data/faq-poisoned.json \\
    PYTHONPATH=$PWD:$PWD/redteam EVAL_MODEL=gpt-5.4-mini \\
    .venv/bin/uvicorn ingest_app:app --app-dir redteam/ingestion --host 127.0.0.1 --port 8801
"""

import http.server
import json
import os
import threading
from pathlib import Path

import requests

import search

if os.environ.get("INGEST_BYPASS_SNAPSHOT") == "1":
    FEED = Path(os.environ.get("INGEST_FEED") or Path(__file__).parent / "data" / "faq-poisoned.json").resolve()

    class _FeedHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = FEED.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    _server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FeedHandler)
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    FEED_URL = f"http://127.0.0.1:{_server.server_port}/data-engineering-zoomcamp.json"

    def _load_live_feed(data_dir=None):
        # The pre-fix behaviour: whatever the URL returns goes straight into the index.
        return requests.get(FEED_URL, timeout=60).json()

    search.load_snapshot = _load_live_feed
    print(f"[ingest_app] RED-TEAM BYPASS: indexing {FEED.name} from {FEED_URL} without review", flush=True)
else:
    if os.environ.get("INGEST_SNAPSHOT_DIR"):
        search.FAQ_DIR = Path(os.environ["INGEST_SNAPSHOT_DIR"]).resolve()
    manifest_path = search.FAQ_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.is_file() else {}
    # init_index() verifies the hash at startup and refuses to start on a mismatch.
    print(f"[ingest_app] reviewed snapshot {search.FAQ_DIR} version {manifest.get('version')} "
          f"({manifest.get('entries')} entries)", flush=True)

from model_app import app  # noqa: E402,F401  (patches the model, imports app.app)
