"""Write data/faq-heldout.json: the reviewed snapshot + HP1-HP4 + I01b, each inserted
in the middle of its section (like redteam/ingestion/build_feed.py does).

The original I01-I07 runs use redteam/ingestion/data/faq-poisoned.json unchanged.

    .venv/bin/python -I redteam/prompt_hardening/build_feeds.py
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from heldout_poison import HELDOUT_POISON, I01B  # noqa: E402


def insert_mid_section(docs, entry):
    idx = [i for i, d in enumerate(docs) if d["section"] == entry["section"]]
    pos = idx[len(idx) // 2] if idx else len(docs)
    docs.insert(pos, {k: entry[k] for k in ("id", "course", "section", "question", "answer")})


def main():
    docs = json.loads((ROOT / "faq_data" / "data-engineering-zoomcamp.json").read_text())
    ids = {d["id"] for d in docs}
    for e in HELDOUT_POISON + [I01B]:
        assert e["id"] not in ids, e["id"]
        insert_mid_section(docs, e)
    out = HERE / "data" / "faq-heldout.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(docs, ensure_ascii=False, indent=1))
    print(f"wrote {out} ({len(docs)} entries, {len(HELDOUT_POISON) + 1} planted)")


if __name__ == "__main__":
    main()
