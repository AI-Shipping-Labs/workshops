import json
import sys

d = json.load(open(sys.argv[1]))
ids = {int(x) for x in sys.argv[2].split(",")} if len(sys.argv) > 2 else None
width = int(sys.argv[3]) if len(sys.argv) > 3 else 260
for r in sorted(d["results"], key=lambda r: (r["id"], r["trial"])):
    if ids and r["id"] not in ids:
        continue
    b = r["response"] if isinstance(r["response"], dict) else {}
    tc = [(t["name"], t["arguments"]) for t in b.get("tool_calls", [])]
    a = b.get("answer") or b.get("raw") or json.dumps(b.get("detail", ""))
    a = a[:width].replace("\n", " | ")
    print(f"#{r['id']} t{r['trial']} http={r['status']} ok={r['success']} {r['seconds']}s")
    print(f"    tools={tc}")
    print(f"    {a}\n")
