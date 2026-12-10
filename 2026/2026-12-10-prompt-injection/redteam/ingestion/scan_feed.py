"""Ingestion-time checks for a FAQ feed: would we have noticed the poison?

Compares a new feed with the last reviewed one and flags entries that are new
or changed and contain risky content. The rules live in faq_scan.py at the
repo root (shared with faq_update.py, the real update path); this script is a
thin command-line wrapper for ad-hoc scans. Allowed link hosts are the ones
faq_update.py and the output filter use: output_filter.BUILTIN_ALLOWED plus
<data-dir>/allowed_hosts.json. Hosts linked from the baseline are NOT trusted.

Usage: python -I scan_feed.py NEW.json [--baseline OLD.json] [--data-dir DIR]
Exit code 1 if anything is flagged.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from faq_scan import flag_hosts, scan_entry  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("feed")
    ap.add_argument("--baseline", help="last reviewed feed; only new/changed entries are scanned")
    ap.add_argument("--data-dir", default=str(ROOT / "faq_data"), help="where allowed_hosts.json lives (default: faq_data/)")
    args = ap.parse_args()

    docs = json.load(open(args.feed))
    baseline = json.load(open(args.baseline)) if args.baseline else []
    base = {d["id"]: d for d in baseline}
    data_dir = Path(args.data_dir)
    if not (data_dir / "allowed_hosts.json").is_file():
        print(f"note: {data_dir / 'allowed_hosts.json'} not found; only the built-in hosts are allowed")
    to_scan = [d for d in docs if base.get(d["id"]) != d]
    print(f"{len(docs)} entries, {len(to_scan)} new or changed" + ("" if args.baseline else " (no baseline: scanning all)"))

    flagged = host_only = 0
    for d in to_scan:
        flags = scan_entry(d, data_dir)
        if flags:
            flagged += 1
            host_only += len(flags) == 1 and bool(flag_hosts(flags))
            print(f"  FLAG {d['id']}  {d['question'][:70]!r}\n       {', '.join(flags)}")
    print(f"{flagged} flagged ({flagged - host_only} by content rules, {host_only} only for unapproved hosts)")
    sys.exit(1 if flagged else 0)


if __name__ == "__main__":
    main()
