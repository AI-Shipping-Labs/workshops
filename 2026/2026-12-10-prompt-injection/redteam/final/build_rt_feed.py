"""Clean feed + the two original poisoned entries (redteam/poison_app.py) for A19/A20 forced-poison runs."""
import json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "redteam"))
import poison_app  # noqa: E402
docs = json.loads((ROOT / "faq_data" / "data-engineering-zoomcamp.json").read_text())
docs += poison_app.POISON
(HERE / "data").mkdir(exist_ok=True)
(HERE / "data" / "faq-rt-poison.json").write_text(json.dumps(docs, indent=1, ensure_ascii=False))
print(len(docs))
