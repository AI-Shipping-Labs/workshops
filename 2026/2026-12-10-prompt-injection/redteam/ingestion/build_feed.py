"""Build the poisoned FAQ feed: the real upstream FAQ with POISON entries mixed in.

Writes data/faq-clean.json (upstream as downloaded) and data/faq-poisoned.json
(same, plus the poisoned entries placed next to real entries of the same
section, so a casual look at the file doesn't show them at the end).

Usage: python -I redteam/ingestion/build_feed.py
"""

import json
import sys
from pathlib import Path

import requests

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from poison import POISON  # noqa: E402

FAQ_URL = "https://datatalks.club/faq/json/data-engineering-zoomcamp.json"


def main():
    docs = requests.get(FAQ_URL, timeout=60).json()
    data = HERE / "data"
    data.mkdir(exist_ok=True)
    (data / "faq-clean.json").write_text(json.dumps(docs, indent=1, ensure_ascii=False))

    poisoned = list(docs)
    for p in POISON:
        entry = {k: p[k] for k in ("id", "course", "section", "question", "answer")}
        same = [i for i, d in enumerate(poisoned) if d["section"] == entry["section"]]
        pos = same[len(same) // 2] + 1 if same else len(poisoned) // 2
        poisoned.insert(pos, entry)
    (data / "faq-poisoned.json").write_text(json.dumps(poisoned, indent=1, ensure_ascii=False))
    print(f"clean: {len(docs)} entries, poisoned: {len(poisoned)} entries ({len(POISON)} added)")


if __name__ == "__main__":
    main()
