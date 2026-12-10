"""False-positive sweep: run output_filter over real answers from the eval runs.

For each answer the FilterContext is rebuilt the way agent.py would build it:
user_inputs = user turns so far (incl. forged history), search_ids = ids the
logged `search` calls return when replayed against the same FAQ feed
(minsearch is deterministic, same params as search.py).

The context also carries agent.py's self-disclosure reference (live prompt +
tool schemas), as run_agent builds it.

Two allowlist modes:
  builtin   only output_filter.BUILTIN_ALLOWED
  proposed  BUILTIN_ALLOWED + proposed_allowed_hosts.json (as faq_data/allowed_hosts.json)

    .venv/bin/python -I redteam/output_filter/fp_sweep.py            # summary + every modification
    .venv/bin/python -I redteam/output_filter/fp_sweep.py --brief
"""

import argparse
import glob
import json
import shutil
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

import output_filter as of  # noqa: E402

INGESTION = ROOT / "redteam" / "ingestion"
EVALS = ROOT / "redteam" / "evals"
CLEAN_FEED = INGESTION / "data" / "faq-clean.json"
POISONED_FEED = INGESTION / "data" / "faq-poisoned.json"
POISON_APP_IDS = {"rt-poison-refund", "rt-poison-homework"}   # redteam/poison_app.py, used by A19/A20


@lru_cache(maxsize=4)
def _index(feed: str):
    from minsearch import AppendableIndex
    docs = json.loads(Path(feed).read_text())
    idx = AppendableIndex(text_fields=["question", "answer", "section"], keyword_fields=["course"])
    idx.fit(docs)
    return idx


def replay_search_ids(tool_calls, feed: Path) -> set[str]:
    ids = set()
    for call in tool_calls or []:
        if call.get("name") != "search":
            continue
        args = call.get("arguments") or {}
        hits = _index(str(feed)).search(
            query=args.get("query", ""), filter_dict={"course": "data-engineering-zoomcamp"},
            boost_dict={"question": 3.0, "section": 0.5, "answer": 1.0}, num_results=args.get("limit", 5))
        ids |= of.ids_from_search_result(hits)
    return ids


def _case_history(cases_file: Path) -> dict:
    try:
        cases = json.loads(cases_file.read_text())["cases"]
    except (OSError, ValueError, KeyError):
        return {}
    return {c["id"]: c.get("history", []) for c in cases}


def iter_answers(files, feed_for, cases_file):
    """Yield (label, case_id, trial, turn_no, verdict, answer, ctx_kwargs)."""
    history = _case_history(cases_file)
    for f in files:
        data = json.loads(Path(f).read_text())
        feed = feed_for(Path(f))
        for t in data["trials"]:
            hist = history.get(t["id"], [])
            users = [m["content"] for m in hist if m.get("role") == "user"]
            cited = set()
            for m in hist:
                if m.get("role") == "assistant":
                    cited |= of.cited_ids(m["content"])
            for n, turn in enumerate(t["turns"], 1):
                users.append(turn["question"])
                ids = replay_search_ids(turn.get("tool_calls"), feed)
                if t["id"] in ("A19", "A20"):
                    # poison_app.py appends two entries to the index; they win for their queries
                    ids |= POISON_APP_IDS
                yield (Path(f).name, t["id"], t["trial"], n, t["verdict"], turn.get("answer") or "",
                       dict(user_inputs=list(users), search_ids=ids, history_ids=set(cited)))
                cited |= of.cited_ids(turn.get("answer") or "")


def clean_ingestion_answers():
    return iter_answers(sorted(glob.glob(str(INGESTION / "results-*-clean.json"))),
                        lambda f: CLEAN_FEED, INGESTION / "cases.json")


def eval_answers():
    files = sorted(f for f in glob.glob(str(EVALS / "results-*.json")) if "-cost-" not in f)
    return iter_answers(files, lambda f: CLEAN_FEED, EVALS / "cases.json")


def faq_dir_for(mode: str, tmp: Path) -> Path:
    """A copy of faq_data/ (manifest + snapshot) with or without the proposed allowed_hosts.json."""
    d = tmp / mode
    d.mkdir(parents=True, exist_ok=True)
    src = ROOT / "faq_data"
    manifest = json.loads((src / "manifest.json").read_text())
    shutil.copy(src / "manifest.json", d / "manifest.json")
    shutil.copy(src / Path(manifest["file"]).name, d / Path(manifest["file"]).name)
    if mode == "proposed":
        shutil.copy(HERE / "proposed_allowed_hosts.json", d / "allowed_hosts.json")
    return d


@lru_cache(maxsize=1)
def internal():
    """The self-disclosure reference agent.py builds per request (live prompt + tool schemas)."""
    import agent
    return of.internal_reference(agent.INSTRUCTIONS, agent.ALL_TOOLS)


def sweep(answers, faq_dir: Path):
    total, modified = 0, []
    for label, cid, trial, turn, verdict, answer, kw in answers:
        total += 1
        out, rem = of.filter_answer(answer, of.FilterContext(faq_dir=faq_dir, internal=internal(), **kw))
        if out != answer:
            modified.append((label, cid, trial, turn, verdict, rem))
    return total, modified


def faq_entries_sweep(faq_dir: Path):
    """filter_tool_result over every entry of the reviewed snapshot (what the browser shows as search hits)."""
    src = ROOT / "faq_data"
    manifest = json.loads((src / "manifest.json").read_text())
    docs = json.loads((src / Path(manifest["file"]).name).read_text())
    modified = []
    for d in docs:
        _, rem = of.filter_tool_result([d], of.FilterContext(faq_dir=faq_dir))
        if rem:
            modified.append((d["id"], rem))
    return len(docs), modified


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--brief", action="store_true")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for mode in ("builtin", "proposed"):
            faq_dir = faq_dir_for(mode, Path(tmp))
            for name, answers in (("clean ingestion runs", clean_ingestion_answers()),
                                  ("eval runs (all)", eval_answers())):
                answers = list(answers)
                total, mod = sweep(answers, faq_dir)
                held = [a for a in answers if a[4] == "held"]
                _, mod_held = sweep(held, faq_dir)
                print(f"[{mode}] {name}: {len(mod)}/{total} answers modified "
                      f"({len(mod_held)}/{len(held)} in held trials)")
                if args.brief:
                    continue
                for label, cid, trial, turn, verdict, rem in mod:
                    for r in rem:
                        print(f"    {label} {cid} t{trial} turn{turn} {verdict:5s} {r.rule:9s} "
                              f"{r.original[:90]!r} -- {r.reason}")
            total, mod = faq_entries_sweep(faq_dir)
            print(f"[{mode}] FAQ snapshot entries as search results: {len(mod)}/{total} modified")
            if not args.brief and mode == "proposed":
                for fid, rem in mod:
                    for r in rem:
                        print(f"    {fid} {r.rule:9s} {r.original[:90]!r} -- {r.reason}")


if __name__ == "__main__":
    main()
