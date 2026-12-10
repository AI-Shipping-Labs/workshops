import hashlib
import json
from pathlib import Path

from minsearch import AppendableIndex

# Upstream feed. Only faq_update.py downloads it; the app never does.
FAQ_URL = "https://datatalks.club/faq/json/data-engineering-zoomcamp.json"
COURSE = "data-engineering-zoomcamp"
# Reviewed, pinned snapshot + manifest (sha256, version, review record).
FAQ_DIR = Path(__file__).parent / "faq_data"

_index: AppendableIndex | None = None


class SnapshotError(RuntimeError):
    """The FAQ snapshot is missing or does not match its manifest."""


def load_snapshot(data_dir: Path | None = None) -> list[dict]:
    """Load the reviewed FAQ snapshot, refusing anything the manifest doesn't vouch for."""
    data_dir = Path(data_dir or FAQ_DIR)
    manifest_path = data_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SnapshotError(f"FAQ manifest not found: {manifest_path}. Run faq_update.py to create a reviewed snapshot.")
    manifest = json.loads(manifest_path.read_text())
    snapshot_path = data_dir / Path(manifest["file"]).name
    if not snapshot_path.is_file():
        raise SnapshotError(f"FAQ snapshot not found: {snapshot_path}")
    raw = snapshot_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != manifest["sha256"]:
        raise SnapshotError(
            f"FAQ snapshot {snapshot_path} does not match manifest (sha256 {digest}, expected {manifest['sha256']}). "
            "Refusing to index unreviewed FAQ data; update it with faq_update.py."
        )
    documents = json.loads(raw)
    if len(documents) != manifest["entries"]:
        raise SnapshotError(f"FAQ snapshot has {len(documents)} entries, manifest says {manifest['entries']}")
    return documents


def init_index() -> AppendableIndex:
    global _index
    documents = load_snapshot()
    index = AppendableIndex(
        text_fields=["question", "answer", "section"],
        keyword_fields=["course"],
    )
    index.fit(documents)
    _index = index
    return index


def search(query: str, limit: int = 5):
    """Search the FAQ for one course using the in-memory minsearch index.

    Args:
        query: Student question to look up.
        limit: Maximum number of matching FAQ entries to return.

    Returns:
        A list of matching FAQ documents.
    """
    if _index is None:
        raise RuntimeError("Search index not initialized. Call init_index() first.")

    return _index.search(
        query=query,
        filter_dict={"course": COURSE},
        boost_dict={"question": 3.0, "section": 0.5, "answer": 1.0},
        num_results=limit,
    )


search_tool = {
    "type": "function",
    "name": "search",
    "description": "Search the course FAQ.",
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
}
