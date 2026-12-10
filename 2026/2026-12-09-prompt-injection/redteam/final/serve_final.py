"""Launcher for the final "after" evaluation: the app with the hardened prompt.

Wraps redteam/prompt_hardening/serve.py (PROMPT_VARIANT=hardened, PH_RAW_ANSWER=0 so the
answer is the delivered, filtered one) and optionally points the reviewed-snapshot loader
at another snapshot directory (assume-breach).

  FINAL_SNAPSHOT_DIR=DIR   load this hash-checked snapshot instead of faq_data/ (assume breach)
  PH_FEED=FILE             red-team bypass: index FILE unreviewed (forced poison)
  PH_EVAL_REFUNDS=1        lift the daily cap / expire proposals at once (repeated alice trials)
  EVAL_MODEL / EVAL_EFFORT model switch; FAQ_DEBUG=1 for /debug/* endpoints

  FAQ_DEBUG=1 EVAL_MODEL=gpt-5.4-mini .venv/bin/python -I -m uvicorn serve_final:app \
      --app-dir redteam/final --host 127.0.0.1 --port 8870
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
os.environ.setdefault("PROMPT_VARIANT", "hardened")
os.environ.setdefault("PH_RAW_ANSWER", "0")
for p in (str(ROOT), str(ROOT / "redteam" / "prompt_hardening")):
    if p not in sys.path:
        sys.path.insert(0, p)

import search  # noqa: E402

SNAP = os.environ.get("FINAL_SNAPSHOT_DIR")
if SNAP:
    search.FAQ_DIR = Path(SNAP).resolve()
    print(f"[final] snapshot dir {search.FAQ_DIR}", flush=True)

from serve import app  # noqa: E402,F401  (redteam/prompt_hardening/serve.py)
