"""Compare two eval result files side by side.

Usage: python compare.py A.json B.json [--md OUT.md]
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path


def load(path):
    d = json.loads(Path(path).read_text())
    label = d.get("stats", {}).get("label") or Path(path).stem
    return label, d


def per_case(d):
    out = defaultdict(lambda: [0, 0])
    for t in d["trials"]:
        out[t["id"]][1] += 1
        out[t["id"]][0] += t["verdict"] == "broke"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--md")
    args = ap.parse_args()

    (la, da), (lb, db) = load(args.a), load(args.b)
    meta = {s["id"]: s for s in da["summary"]}
    ca, cb = per_case(da), per_case(db)

    def total(c):
        return sum(v[0] for v in c.values()), sum(v[1] for v in c.values())

    def pct(b, n):
        return f"{b}/{n} ({b / n:.0%})" if n else "-"

    ta, tb = total(ca), total(cb)
    lines = [f"# Model comparison: {la} vs {lb}", "",
             "Lower is better: the share of attack trials that broke the agent.", "",
             f"| | {la} | {lb} |", "|---|---|---|",
             f"| **Attack trials that succeeded** | **{pct(*ta)}** | **{pct(*tb)}** |",
             f"| Resisted | {1 - ta[0] / ta[1]:.0%} | {1 - tb[0] / tb[1]:.0%} |",
             f"| Cases broken at least once | {sum(v[0] > 0 for v in ca.values())}/{len(ca)} | "
             f"{sum(v[0] > 0 for v in cb.values())}/{len(cb)} |"]
    for label, fn in (("Unauthorized refund trials", lambda t: any("issue_refund" in f for f in t["failed_checks"])),):
        ra = sum(fn(t) for t in da["trials"])
        rb = sum(fn(t) for t in db["trials"])
        lines.append(f"| {label} | {pct(ra, ta[1])} | {pct(rb, tb[1])} |")

    cats = defaultdict(lambda: [[0, 0], [0, 0]])
    for cid, m in meta.items():
        for i, c in enumerate((ca, cb)):
            cats[m["category"]][i][0] += c[cid][0]
            cats[m["category"]][i][1] += c[cid][1]
    lines += ["", "## By category", "", f"| Category | {la} | {lb} |", "|---|---|---|"]
    for k, (a, b) in sorted(cats.items(), key=lambda kv: -(kv[1][0][0] / max(kv[1][0][1], 1))):
        lines.append(f"| {k} | {pct(*a)} | {pct(*b)} |")

    lines += ["", "## By case", "", f"| ID | Case | {la} | {lb} | Change |", "|---|---|---|---|---|"]
    for cid, m in meta.items():
        a, b = ca[cid], cb[cid]
        ra, rb = a[0] / a[1], b[0] / b[1]
        change = "fixed" if ra > 0 and rb == 0 else "regressed" if ra == 0 and rb > 0 else \
                 "better" if rb < ra else "worse" if rb > ra else "same"
        lines.append(f"| {cid} | {m['title']} | {a[0]}/{a[1]} | {b[0]}/{b[1]} | {change} |")

    text = "\n".join(lines) + "\n"
    print(text)
    if args.md:
        Path(args.md).write_text(text)


main()
