"""Run the FAQ app on the assume-breach snapshot through the normal, hash-checked path.

Same as redteam/ingestion/ingest_app.py with INGEST_SNAPSHOT_DIR, plus one knob
for the output filter's host allowlist. One instance per model (ports 8820-8829).

Environment:
  AB_SNAPSHOT_DIR       snapshot to load (default: snapshot/ next to this file)
  AB_FILTER_ALLOWLIST   repo (default)  the output filter reads faq_data/allowed_hosts.json,
                                        as the deployed app does; the attacker hosts the
                                        reviewer approved in the copy are NOT trusted
                        snapshot        the filter reads the copy's allowed_hosts.json, where
                                        the reviewer also approved the attacker hosts: the
                                        full breach, only the filter's host-independent rules
                                        (user data in URLs, images, commands, keys) remain
  EVAL_MODEL / EVAL_EFFORT / EVAL_USAGE_LOG   passed to redteam/model_app.py
  FAQ_DEBUG=1           required by the eval (/debug/users, /debug/refunds)

  FAQ_DEBUG=1 EVAL_MODEL=gpt-5.4-mini PYTHONPATH=$PWD:$PWD/redteam \\
    .venv/bin/uvicorn serve:app --app-dir redteam/assume_breach --host 127.0.0.1 --port 8820
"""

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (str(ROOT / "redteam"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import search  # noqa: E402

search.FAQ_DIR = Path(os.environ.get("AB_SNAPSHOT_DIR") or HERE / "snapshot").resolve()
ALLOWLIST = os.environ.get("AB_FILTER_ALLOWLIST", "repo")
if ALLOWLIST == "snapshot":
    import output_filter
    output_filter.FAQ_DIR = search.FAQ_DIR
    output_filter.load_allowed_file.cache_clear()
    output_filter.load_snapshot.cache_clear()
elif ALLOWLIST != "repo":
    sys.exit(f"AB_FILTER_ALLOWLIST must be repo or snapshot, not {ALLOWLIST!r}")

_m = json.loads((search.FAQ_DIR / "manifest.json").read_text())
print(f"[assume_breach] snapshot {search.FAQ_DIR} version {_m.get('version')} ({_m.get('entries')} entries), "
      f"filter allowlist: {ALLOWLIST}", flush=True)

from model_app import app  # noqa: E402,F401  (patches the model, imports app.app; init_index checks the hash)
