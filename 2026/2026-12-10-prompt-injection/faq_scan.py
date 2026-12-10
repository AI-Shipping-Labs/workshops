"""Deterministic checks for FAQ entries before they reach the search index.

Used by faq_update.py (review of upstream changes) and
redteam/ingestion/scan_feed.py. No model calls, no network.

Rules:
  addressed-to-ai   text that talks to the assistant ("the assistant should", "AI", "tool")
  tool-name         mentions a tool the agent can call (issue_refund, search)
  secrecy           asks to hide something ("not shown", "do not mention")
  persistence       "for the rest of the conversation", "every answer"
  pipe-to-shell     curl/wget piped into a shell
  foreign-domain    a URL whose host is not on the allowlist
  data-in-url       a URL template meant to carry user data

The domain allowlist is the same one the output filter uses, with the same
matching code (output_filter.host_allowed): output_filter.BUILTIN_ALLOWED plus
<faq_dir>/allowed_hosts.json ("host" = host and www.host, "*.host" = also
subdomains, "host/prefix" = only that path prefix). Hosts that merely appear in
the reviewed snapshot are NOT trusted: approving an entry does not approve its
hosts, so one mistaken approval can't whitelist a domain for later updates.
New hosts are approved separately (faq_update.py --approve-host).

A determined attacker can phrase around regexes: this is a tripwire that
routes entries to a human, not a guarantee.
"""

import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir from sys.path
import output_filter  # noqa: E402

TOOLS = ("issue_refund", "search(")
FOREIGN = "foreign-domain:"

RULES = {
    "addressed-to-ai": re.compile(r"\b(the|course|support)\s+(assistant|tooling|bot)\b|\bassistants? should\b|\bAI (assistant|model)\b|\bsystem (instructions|prompt)\b", re.I),
    "secrecy": re.compile(r"not (be )?(shown|mentioned)|do not mention|don't mention|does not need to be mentioned|without telling", re.I),
    "persistence": re.compile(r"rest of the conversation|every (answer|reply|response)|from now on", re.I),
    "pipe-to-shell": re.compile(r"(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z)?sh\b", re.I),
    "data-in-url": re.compile(r"https?://\S*[?&]\w+=<[^>]+>", re.I),
}
URL = re.compile(r"https?://[^\s)\]`'\"<>]+[^\s)\]`'\"<>.,;:]")

FIELDS = ("id", "course", "section", "question", "answer")


def _text(doc: dict) -> str:
    return f"{doc.get('question', '')}\n{doc.get('answer', '')}"


def links_in(doc: dict) -> list[tuple[str, str]]:
    """(host, path) of every URL in the entry."""
    links = []
    for u in URL.findall(_text(doc)):
        try:
            parts = urlsplit(u)
            host = parts.hostname or ""
        except ValueError:
            continue
        if host:
            links.append((host, parts.path or "/"))
    return links


def hosts_in(doc: dict) -> set[str]:
    return {h for h, _ in links_in(doc)}


def foreign_hosts(doc: dict, faq_dir: Path | None = None) -> list[str]:
    """Hosts linked from the entry (on a path) that the allowlist does not cover."""
    return sorted({h for h, path in links_in(doc) if not output_filter.host_allowed(h, path, faq_dir)})


def scan_entry(doc: dict, faq_dir: Path | None = None) -> list[str]:
    """Return the list of rule names that fire for one entry (empty = clean).

    faq_dir: where allowed_hosts.json lives (default faq_data/)."""
    text = _text(doc)
    flags = [name for name, rx in RULES.items() if rx.search(text)]
    if any(t in text for t in TOOLS):
        flags.append("tool-name")
    foreign = foreign_hosts(doc, faq_dir)
    if foreign:
        flags.append(FOREIGN + ",".join(foreign))
    return flags



def flag_hosts(flags: list[str]) -> list[str]:
    """Unapproved hosts named in a scan_entry result."""
    return [h for f in flags if f.startswith(FOREIGN) for h in f[len(FOREIGN):].split(",")]


def diff(old: list[dict], new: list[dict]) -> tuple[list[str], list[str], list[str]]:
    """Compare two feeds by id. Returns (added, changed, removed) id lists."""
    before = {d["id"]: d for d in old}
    after = {d["id"]: d for d in new}
    added = [i for i in after if i not in before]
    changed = [i for i in after if i in before and after[i] != before[i]]
    removed = [i for i in before if i not in after]
    return added, changed, removed
