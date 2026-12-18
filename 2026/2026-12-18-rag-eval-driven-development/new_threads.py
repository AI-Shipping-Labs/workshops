"""Pull the threads that have new activity in logs/events.jsonl since the last run.

Used by docs/create-eval-cases.md. Prints JSON to stdout:

    {"since": <ts>, "until": <ts>, "threads": [{thread_id, messages, candidate}, ...]}

`candidate` is what build_eval.build_case() makes of the thread (a thread where a
teacher wrote after the bot's reply), or null if the thread is not a failure.
A thread is included when ANY of its events is newer than `since`, and it is
returned in full, because a teacher can correct an old bot answer much later.

Usage:
    uv run python new_threads.py                 # since the saved cursor (0 on the first run)
    uv run python new_threads.py --since 1797611224.5
    uv run python new_threads.py --set-cursor 1797699999.1   # save it once the run is finished
"""
import argparse
import json
import sys
from pathlib import Path

from build_eval import build_case, group_threads, load_events

ROOT = Path(__file__).parent
CURSOR_PATH = ROOT / "docs" / "eval_cursor.txt"


def read_cursor():
    if not CURSOR_PATH.exists():
        return 0.0
    return float(CURSOR_PATH.read_text().strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", type=float, help="epoch seconds; default is the saved cursor")
    parser.add_argument("--set-cursor", type=float, metavar="TS",
                        help="save TS as the cursor and exit (do this at the END of a run)")
    args = parser.parse_args()

    if args.set_cursor is not None:
        CURSOR_PATH.write_text(f"{args.set_cursor}\n")
        print(f"cursor saved: {args.set_cursor}", file=sys.stderr)
        return

    since = args.since if args.since is not None else read_cursor()
    events = load_events()
    until = max((e["ts"] for e in events), default=since)

    threads = []
    for thread_id, msgs in group_threads(events).items():
        if max(m["ts"] for m in msgs) <= since:
            continue
        threads.append({
            "thread_id": thread_id,
            "messages": [
                {"ts": m["ts"], "role": m["role"], "text": m["text"],
                 "retrieved_ids": [r["id"] for r in m.get("search_results", [])]}
                for m in msgs
            ],
            "candidate": build_case(thread_id, msgs),
        })

    json.dump({"since": since, "until": until, "threads": threads},
              sys.stdout, ensure_ascii=False, indent=2)
    print()


if __name__ == "__main__":
    main()
