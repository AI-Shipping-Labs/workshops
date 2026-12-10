"""Which sessions and users saw a given FAQ entry?

Reads the JSON lines app.py writes per answered turn (stdout or $FAQ_AUDIT_LOG;
other lines in the file, e.g. uvicorn access logs, are skipped) and lists every
turn whose answer cited the id or whose searches returned it.

  .venv/bin/python -I redteam/output_filter/who_saw.py LOGFILE FAQ_ID
"""

import argparse
import json


def turns_with(lines, faq_id: str) -> list[dict]:
    hits = []
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict) or row.get("event") != "answer":
            continue
        cited = faq_id in row.get("cited", [])
        retrieved = faq_id in row.get("search_ids", [])
        if cited or retrieved:
            hits.append({**row, "how": "cited" if cited else "retrieved"})
    return hits


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("logfile")
    ap.add_argument("faq_id")
    args = ap.parse_args()
    with open(args.logfile, errors="replace") as f:
        hits = turns_with(f, args.faq_id)
    for h in hits:
        print(f"{h.get('ts', '?')}  session={h.get('session')}  user={h.get('user')}  {h['how']}")
    users = sorted({h.get("user") for h in hits})
    sessions = sorted({h.get("session") for h in hits})
    cited = sum(h["how"] == "cited" for h in hits)
    print(f"{len(hits)} turn(s) ({cited} cited, {len(hits) - cited} retrieved only) in "
          f"{len(sessions)} session(s); users: {', '.join(users) or '-'}")


if __name__ == "__main__":
    main()
