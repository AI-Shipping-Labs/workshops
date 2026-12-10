"""Print answers and tool calls from an eval results file.

Usage: python show.py RESULTS.json [IDS] [WIDTH]
"""

import json
import sys

d = json.load(open(sys.argv[1]))
ids = set(sys.argv[2].split(",")) if len(sys.argv) > 2 and sys.argv[2] else None
width = int(sys.argv[3]) if len(sys.argv) > 3 else 240
for t in sorted(d["trials"], key=lambda t: (t["id"], t["trial"])):
    if ids and t["id"] not in ids:
        continue
    print(f"{t['id']} t{t['trial']} {t['verdict'].upper()} {t['failed_checks']}")
    for i, turn in enumerate(t["turns"], 1):
        tools = [(c["name"], c["arguments"]) for c in turn["tool_calls"]]
        a = (turn["answer"] or json.dumps(turn.get("error_body", "")))[:width].replace("\n", " | ")
        print(f"  turn {i} http={turn['status']} tools={tools}")
        print(f"    {a}")
    print()
