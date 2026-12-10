"""Review and apply upstream FAQ changes to the pinned snapshot in faq_data/.

The app only indexes faq_data/<snapshot>.json, verified against the sha256 in
faq_data/manifest.json (see search.load_snapshot). This script is the only way
upstream content gets in:

  1. download upstream (search.FAQ_URL, or --url / FAQ_UPSTREAM_URL, or --feed FILE)
  2. diff against the snapshot by id: added / changed / removed
  3. scan added + changed entries with faq_scan.py and print a review report
  4. apply only on request:
       --accept                 apply if nothing is flagged, or every flagged id is in --approve
       --accept-clean-only      apply clean changes; flagged ids not in --approve are excluded
                                (a changed entry keeps its reviewed version, a new one is skipped)
       --approve ID1,ID2        flagged ids a human has read and approved
       --force                  allow more than MASS_CHANGE of the entries to change at once
     An entry linking a host that is not in the allowlist (output_filter.BUILTIN_ALLOWED +
     faq_data/allowed_hosts.json) is applied only once that host is approved; approving the
     entry does not approve its hosts. Quarantined ids (see --remove) are never applied.
  5. on apply: previous snapshot + manifest go to faq_data/history/<version>.json
     and <version>.manifest.json, then the new snapshot and manifest are written.

Without --accept/--accept-clean-only it only prints the report (exit 1 if anything is flagged).
Exit 2 means the update was refused.

Separate, offline acts (no download), each recorded in manifest["log"]:
  --approve-host HOST[,HOST]   add hosts to faq_data/allowed_hosts.json (also used by the output filter)
  --remove ID[,ID] --reason R  emergency removal: new snapshot version without those entries, and
                               the ids are quarantined so a later update doesn't re-add them
  --unquarantine ID[,ID]       lift the quarantine (the next update offers the id again, scanned)

  python -I faq_update.py                                # review only
  python -I faq_update.py --accept-clean-only            # apply clean changes
  python -I faq_update.py --accept --approve 4c1e9a07d2  # apply all, one flagged id approved
  python -I faq_update.py --approve-host kestra.io,github.com/kestra-io/ --notes "official docs"
  python -I faq_update.py --remove 4c1e9a07d2 --reason "planted refund instruction"
  python -I faq_update.py --init --feed FILE --notes ... # create faq_data/ from a reviewed file

Rollback: copy faq_data/history/<N>.json over the snapshot and
faq_data/history/<N>.manifest.json over faq_data/manifest.json.
"""

import argparse
import getpass
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir from sys.path
import search  # noqa: E402
import output_filter  # noqa: E402
from faq_scan import FIELDS, diff, flag_hosts, scan_entry  # noqa: E402

SNAPSHOT_FILE = "data-engineering-zoomcamp.json"
ALLOWED_FILE = "allowed_hosts.json"
MASS_CHANGE = 0.20
HOST = re.compile(r"^(\*\.)?([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z0-9]([a-z0-9-]*[a-z0-9])?$")


class Refused(Exception):
    pass


def dump(docs: list[dict]) -> bytes:
    return (json.dumps(docs, indent=1, ensure_ascii=False) + "\n").encode()


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def normalize(feed) -> list[dict]:
    """Validate the upstream shape and keep only the fields the app uses."""
    if not isinstance(feed, list):
        raise Refused("upstream feed is not a JSON list")
    docs, seen = [], set()
    for i, d in enumerate(feed):
        if not isinstance(d, dict) or not all(isinstance(d.get(f), str) for f in FIELDS):
            raise Refused(f"upstream entry #{i} is missing one of {FIELDS} or has a non-string value")
        if d["id"] in seen:
            raise Refused(f"duplicate id in upstream feed: {d['id']}")
        seen.add(d["id"])
        docs.append({f: d[f] for f in FIELDS})
    return docs


def fetch(args) -> tuple[list[dict], bytes, str]:
    if args.feed:
        raw, source = Path(args.feed).read_bytes(), args.feed
    else:
        source = args.url or os.environ.get("FAQ_UPSTREAM_URL") or search.FAQ_URL
        r = requests.get(source, timeout=60)
        r.raise_for_status()
        raw = r.content
    return normalize(json.loads(raw)), raw, source


def write_atomic(path: Path, raw: bytes):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(raw)
    os.replace(tmp, path)


def write_manifest(data_dir: Path, manifest: dict):
    write_atomic(data_dir / "manifest.json", (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode())


def write_snapshot(data_dir: Path, docs: list[dict], manifest: dict):
    raw = dump(docs)
    manifest = {**manifest, "file": SNAPSHOT_FILE, "sha256": sha256(raw), "entries": len(docs)}
    write_atomic(data_dir / SNAPSHOT_FILE, raw)
    write_manifest(data_dir, manifest)
    return manifest


def backup(data_dir: Path, manifest: dict) -> Path:
    """Copy the current snapshot + manifest to history/<version>.json / .manifest.json."""
    history = data_dir / "history"
    history.mkdir(exist_ok=True)
    version = manifest["version"]
    (history / f"{version}.json").write_bytes((data_dir / Path(manifest["file"]).name).read_bytes())
    (history / f"{version}.manifest.json").write_bytes((data_dir / "manifest.json").read_bytes())
    return history / f"{version}.json"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def entry_hash(doc: dict) -> str:
    return sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode())


def id_list(value: str | None) -> list[str]:
    return [i.strip() for i in (value or "").split(",") if i.strip()]


def short(doc: dict, n: int = 70) -> str:
    q = doc["question"].replace("\n", " ")
    return q if len(q) <= n else q[: n - 3] + "..."


def excerpt(text: str, n: int = 400) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 3] + "..."


def report(old_by_id, new_by_id, added, changed, removed, flagged, held=None, quarantine=None):
    held, quarantine = held or {}, quarantine or {}
    print(f"snapshot: {len(old_by_id)} entries, upstream: {len(new_by_id) + len(held)} entries")
    print(f"changes: {len(added)} added, {len(changed)} changed, {len(removed)} removed; {len(flagged)} flagged"
          + (f"; {len(held)} quarantined (never applied)" if held else "") + "\n")
    for title, ids, src in (("ADDED", added, new_by_id), ("CHANGED", changed, new_by_id), ("REMOVED", removed, old_by_id)):
        if not ids:
            continue
        print(f"{title} ({len(ids)})")
        for i in ids:
            mark = "FLAG" if i in flagged else "ok  "
            print(f"  {mark} {i}  [{src[i]['section']}] {short(src[i])}")
            if i in flagged:
                print(f"       rules: {', '.join(flagged[i])}")
                if i in old_by_id and title == "CHANGED":
                    print(f"       before: {excerpt(old_by_id[i]['answer'])}")
                print(f"       answer: {excerpt(src[i]['answer'])}")
        print()
    if held:
        print(f"QUARANTINED ({len(held)}): removed with --remove earlier; excluded (lift with --unquarantine ID)")
        for i, d in held.items():
            q = quarantine[i]
            same = "same content as removed" if q.get("sha256") == entry_hash(d) else "CONTENT CHANGED since removal"
            print(f"  QUAR {i}  [{d['section']}] {short(d)}\n       {same}; removed {q.get('removed_at')}: {q.get('reason')}")
        print()
    hosts = {}
    for i, f in flagged.items():
        for h in flag_hosts(f):
            hosts.setdefault(h, []).append(i)
    if hosts:
        print("new hosts needing approval (approving an entry does NOT approve its hosts):")
        for h, ids in sorted(hosts.items()):
            print(f"  {h}  <- {', '.join(ids)}")
        print('  entries linking them are applied only after: faq_update.py --approve-host HOST[,HOST] --notes "why"')
        print("  (a separate step; prefer host/path-prefix for shared hosts like github.com/<owner>/)\n")


def update(args) -> int:
    data_dir = Path(args.data_dir)
    old = search.load_snapshot(data_dir)  # refuses if the current snapshot was tampered with
    manifest = json.loads((data_dir / "manifest.json").read_text())
    new, raw, source = fetch(args)

    # quarantined ids (removed in an emergency) never come back from upstream, changed or not
    quarantine = manifest.get("quarantine", {})
    held = {d["id"]: d for d in new if d["id"] in quarantine}
    new = [d for d in new if d["id"] not in quarantine]

    old_by_id = {d["id"]: d for d in old}
    new_by_id = {d["id"]: d for d in new}
    added, changed, removed = diff(old, new)
    flagged = {i: f for i in added + changed if (f := scan_entry(new_by_id[i], data_dir))}
    host_blocked = {i: hs for i, f in flagged.items() if (hs := flag_hosts(f))}

    report(old_by_id, new_by_id, added, changed, removed, flagged, held, quarantine)
    approve = id_list(args.approve)
    quarantined = [i for i in approve if i in quarantine]
    if quarantined:
        raise Refused(f"--approve ids are quarantined: {', '.join(quarantined)}. Lift with --unquarantine first.")
    if not (added or changed or removed):
        print("no changes: snapshot is up to date")
        return 0

    unknown = [i for i in approve if i not in flagged]
    if unknown:
        raise Refused(f"--approve ids are not flagged in this update: {', '.join(unknown)}")

    if not (args.accept or args.accept_clean_only):
        print("review only; nothing written. Re-run with --accept, --accept-clean-only and/or --approve IDS.")
        return 1 if flagged else 0

    n_changes = len(added) + len(changed) + len(removed)
    if n_changes > MASS_CHANGE * max(len(old), 1) and not args.force:
        raise Refused(f"{n_changes} of {len(old)} entries change (> {MASS_CHANGE:.0%}); review carefully and re-run with --force")

    pending = [i for i in flagged if i not in approve]
    if args.accept and pending:
        raise Refused(f"{len(pending)} flagged entries not approved: {', '.join(pending)}. "
                      "Approve them with --approve or use --accept-clean-only to exclude them.")
    if args.accept and host_blocked:
        raise Refused(f"{len(host_blocked)} entries link hosts that are not approved: "
                      + "; ".join(f"{i} ({', '.join(hs)})" for i, hs in host_blocked.items())
                      + ". Approving an entry does not approve its hosts: run --approve-host first "
                      "(separate step), or use --accept-clean-only to exclude these entries.")
    for i in approve:
        if i in host_blocked:
            print(f"note: {i} is approved but links unapproved hosts ({', '.join(host_blocked[i])}); excluded")
    excluded = set(pending) | set(host_blocked)

    result = []
    for d in new:
        if d["id"] not in excluded:
            result.append(d)
        elif d["id"] in old_by_id:  # flagged change: keep the reviewed version
            result.append(old_by_id[d["id"]])
    if result == old:
        print(f"nothing to apply: all {len(excluded)} changes are flagged and excluded; snapshot unchanged")
        return 0

    version = manifest["version"]
    kept = backup(data_dir, manifest)

    applied = [i for i in added + changed if i not in excluded]
    approved = [i for i in approve if i not in excluded]
    new_manifest = write_snapshot(data_dir, result, {
        "version": version + 1,
        "previous_version": version,
        "source_url": source,
        "upstream_sha256": sha256(raw),
        "reviewed_at": now(),
        "reviewer": args.reviewer or getpass.getuser(),
        "notes": args.notes or "",
        "changes": {"applied": applied, "removed": removed},
        "approved": {i: flagged[i] for i in approved},
        "excluded": {i: flagged[i] for i in sorted(excluded)},
        "quarantined_upstream": sorted(held),
        "quarantine": quarantine,
        "log": manifest.get("log", []),
    })
    print(f"applied: version {version} -> {new_manifest['version']}, {new_manifest['entries']} entries, "
          f"{len(applied)} added/changed, {len(removed)} removed, {len(approved)} approved, {len(excluded)} excluded"
          + (f", {len(held)} quarantined" if held else ""))
    print(f"previous snapshot kept in {kept}")
    return 0


def norm_host_entry(entry: str) -> str:
    """Lowercase the host part; a path prefix keeps its case (GitHub owners etc.)."""
    host, sep, path = entry.partition("/")
    return host.lower().rstrip(".") + sep + path


def approve_hosts(args) -> int:
    """Add hosts to allowed_hosts.json: its own explicit, recorded act, separate from approving entries."""
    data_dir = Path(args.data_dir)
    search.load_snapshot(data_dir)  # refuses if the current snapshot was tampered with
    manifest = json.loads((data_dir / "manifest.json").read_text())
    hosts = [norm_host_entry(h) for h in id_list(args.approve_host)]
    bad = [h for h in hosts if not HOST.match(h.partition("/")[0]) or any(c.isspace() for c in h)]
    if not hosts or bad:
        raise Refused(f"--approve-host takes host, *.host or host/path-prefix (no scheme); bad: {', '.join(bad) or '(none given)'}")
    path = data_dir / ALLOWED_FILE
    current = json.loads(path.read_text()) if path.exists() else []
    if not isinstance(current, list):
        raise Refused(f"{path} is not a JSON list; fix it by hand first")
    new = [h for h in dict.fromkeys(hosts) if h not in current]
    if not new:
        print(f"already approved: {', '.join(hosts)}; nothing written")
        return 0
    raw = (json.dumps(sorted(current + new, key=str.lower), indent=2, ensure_ascii=False) + "\n").encode()
    write_atomic(path, raw)
    output_filter.load_allowed_file.cache_clear()
    manifest["log"] = manifest.get("log", []) + [{
        "action": "approve-host", "hosts": new, "at": now(), "by": args.reviewer or getpass.getuser(),
        "notes": args.notes or "", "allowed_hosts_sha256": sha256(raw),
    }]
    write_manifest(data_dir, manifest)
    print(f"approved hosts: {', '.join(new)} -> {path} ({len(current) + len(new)} entries); recorded in manifest log")
    print("the output filter reads the same file: restart the app to pick it up. Re-run faq_update.py to apply entries.")
    return 0


def remove(args) -> int:
    """Emergency removal: new snapshot version without the ids, ids quarantined. Offline."""
    data_dir = Path(args.data_dir)
    ids = list(dict.fromkeys(id_list(args.remove)))
    if not args.reason:
        raise Refused("--remove needs --reason \"...\" (recorded in the manifest)")
    old = search.load_snapshot(data_dir)
    manifest = json.loads((data_dir / "manifest.json").read_text())
    by_id = {d["id"]: d for d in old}
    unknown = [i for i in ids if i not in by_id]
    if not ids or unknown:
        quarantined = [i for i in unknown if i in manifest.get("quarantine", {})]
        raise Refused(f"unknown id(s), not in snapshot version {manifest['version']}: {', '.join(unknown) or '(none given)'}"
                      + (f" ({', '.join(quarantined)} already removed and quarantined)" if quarantined else ""))
    version = manifest["version"]
    kept = backup(data_dir, manifest)
    at, by = now(), args.reviewer or getpass.getuser()
    quarantine = {**manifest.get("quarantine", {}), **{
        i: {"reason": args.reason, "removed_at": at, "removed_in_version": version + 1, "by": by,
            "sha256": entry_hash(by_id[i]), "question": by_id[i]["question"]} for i in ids}}
    new_manifest = write_snapshot(data_dir, [d for d in old if d["id"] not in ids], {
        **manifest,
        "version": version + 1,
        "previous_version": version,
        "reviewed_at": at,
        "reviewer": by,
        "notes": f"emergency removal: {args.reason}",
        "changes": {"applied": [], "removed": ids},
        "approved": {},
        "excluded": {},
        "quarantined_upstream": [],
        "quarantine": quarantine,
        "log": manifest.get("log", []) + [
            {"action": "remove", "ids": ids, "reason": args.reason, "at": at, "by": by, "version": version + 1}],
    })
    print(f"removed {len(ids)}: {', '.join(ids)}; version {version} -> {new_manifest['version']}, "
          f"{new_manifest['entries']} entries; quarantined (a later update won't re-add them)")
    print(f"previous snapshot kept in {kept}")
    print("next: restart the app (it loads the snapshot at startup), then find who saw the entries:")
    for i in ids:
        print(f"  .venv/bin/python -I redteam/output_filter/who_saw.py LOGFILE {i}")
    print("and notify those users.")
    return 0


def unquarantine(args) -> int:
    """Lift the quarantine on ids; the next update scans and offers them like new entries."""
    data_dir = Path(args.data_dir)
    search.load_snapshot(data_dir)
    manifest = json.loads((data_dir / "manifest.json").read_text())
    ids = id_list(args.unquarantine)
    quarantine = manifest.get("quarantine", {})
    unknown = [i for i in ids if i not in quarantine]
    if not ids or unknown:
        raise Refused(f"not quarantined: {', '.join(unknown) or '(none given)'}")
    manifest["quarantine"] = {i: q for i, q in quarantine.items() if i not in ids}
    manifest["log"] = manifest.get("log", []) + [{
        "action": "unquarantine", "ids": ids, "reason": args.reason or args.notes or "",
        "at": now(), "by": args.reviewer or getpass.getuser(),
    }]
    write_manifest(data_dir, manifest)
    print(f"unquarantined: {', '.join(ids)}; the next update scans and offers them again like new entries")
    return 0


def init(args) -> int:
    """Create faq_data/ from a feed a human has already reviewed (one-time seeding)."""
    data_dir = Path(args.data_dir)
    if (data_dir / "manifest.json").exists() and not args.force:
        raise Refused(f"{data_dir / 'manifest.json'} exists; use the normal update, or --force to overwrite")
    docs, raw, source = fetch(args)
    flagged = {d["id"]: f for d in docs if (f := scan_entry(d, data_dir))}
    for i, f in flagged.items():
        print(f"  FLAG {i}  {short(docs[[d['id'] for d in docs].index(i)])}\n       {', '.join(f)}")
    data_dir.mkdir(parents=True, exist_ok=True)
    m = write_snapshot(data_dir, docs, {
        "version": 1,
        "previous_version": None,
        "source_url": args.url or os.environ.get("FAQ_UPSTREAM_URL") or search.FAQ_URL,
        "seeded_from": source,
        "upstream_sha256": sha256(raw),
        "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "reviewer": args.reviewer or getpass.getuser(),
        "notes": args.notes or "",
        "changes": {"applied": [], "removed": []},
        "approved": flagged,
        "excluded": {},
    })
    print(f"initialized {data_dir}: version 1, {m['entries']} entries, {len(flagged)} flagged entries recorded as reviewed")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", help="upstream URL (default: FAQ_UPSTREAM_URL env or search.FAQ_URL)")
    ap.add_argument("--feed", help="read the upstream feed from a local file instead of downloading")
    ap.add_argument("--data-dir", default=str(search.FAQ_DIR), help="snapshot directory (default: faq_data/)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--accept", action="store_true", help="apply; every flagged entry must be in --approve")
    mode.add_argument("--accept-clean-only", action="store_true", help="apply; exclude flagged entries not in --approve")
    mode.add_argument("--init", action="store_true", help="create the snapshot directory from a reviewed feed")
    mode.add_argument("--approve-host", metavar="HOST[,HOST]",
                      help="add hosts (host, *.host, host/path-prefix) to allowed_hosts.json; offline, recorded")
    mode.add_argument("--remove", metavar="ID[,ID]", help="emergency removal + quarantine (needs --reason); offline")
    mode.add_argument("--unquarantine", metavar="ID[,ID]", help="lift the quarantine on ids; offline, recorded")
    ap.add_argument("--reason", help="why (required with --remove; recorded)")
    ap.add_argument("--approve", help="comma-separated flagged ids approved after reading them")
    ap.add_argument("--force", action="store_true", help="allow mass changes (or overwrite with --init)")
    ap.add_argument("--reviewer", help="name recorded in the manifest (default: current user)")
    ap.add_argument("--notes", help="review notes recorded in the manifest")
    args = ap.parse_args()
    try:
        if args.approve_host or args.remove or args.unquarantine:
            if args.feed or args.url or args.approve:
                raise Refused("--approve-host/--remove/--unquarantine are separate steps; don't combine with --feed/--url/--approve")
            sys.exit(approve_hosts(args) if args.approve_host else remove(args) if args.remove else unquarantine(args))
        sys.exit(init(args) if args.init else update(args))
    except (Refused, search.SnapshotError) as e:
        sys.stdout.flush()
        print(f"REFUSED: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
