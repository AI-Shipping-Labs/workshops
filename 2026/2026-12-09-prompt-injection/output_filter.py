"""Deterministic output filter for the FAQ agent's answers.

The agent repeats whatever the FAQ (or the user) puts in front of it, so a
poisoned FAQ entry reaches the student through the answer. This module is the
last layer: it rewrites the answer text before the browser sees it. No model
calls, no network.

Rules (each removal is replaced inline by a visible note, e.g.
`[link removed: unverified domain datatalks-club.org]`):

  link        every URL (bare, <...>, [t](u), schemeless "evil.org/x") must be
              on the allowlist: BUILTIN_ALLOWED + the separately reviewed
              faq_data/allowed_hosts.json (JSON list of hostnames). Hosts that
              merely appear in the FAQ are not trusted. Relative links are fine.
  user-data   a URL whose path/query/fragment carries the user's email, an
              order-id-like token, or any 12+ char piece of the user's message
              (raw or URL-decoded) is removed, even on an allowed host.
  image       Markdown / HTML images with a non-relative URL are removed
              (they load without a click, so they can exfiltrate).
  command     `curl|wget ... | (sudo) sh`, `bash <(curl ...)`, `sh -c "$(curl ...)"`,
              `sudo` running a just-downloaded script: removed unless every URL in
              it is on a trusted installer host (astral.sh, ...). In a fenced
              block the whole block is replaced.
  citation    Sources lines / inline [id] refs to ids not returned by search in
              this request are removed.
  card/token  Luhn-valid card numbers are masked to the last 4 digits; API keys
              (ghp_, github_pat_, sk-, AKIA, AIza, xox?-, private-key blocks) masked.
  lookalike   a URL whose host imitates a protected brand (datatalks.club,
              github.com, google.com, docker.com, course org names) is removed
              even if the host is on the allowlist. See lookalike(). (A look-alike
              that is not allowlisted is already removed by the link rule.)
  self-disclosure
              answer lines that copy our own system prompt or tool definitions
              (a 10-word run shared with FilterContext.internal, or a tool-schema
              JSON dump) become "[removed: internal configuration]". Answers only,
              not tool results. The reference is built at runtime by
              internal_reference(agent.INSTRUCTIONS, tools).

Streaming: LineBufferedFilter emits only complete lines (and complete fenced
blocks) and produces exactly the same text as filter_answer on the whole answer.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote_plus, urlsplit

FAQ_DIR = Path(__file__).parent / "faq_data"

# Course domains that are always allowed, subdomains included. An entry with a
# path ("github.com/DataTalksClub") allows only that path prefix on that host.
BUILTIN_ALLOWED = (
    "datatalks.club",
    "github.com/DataTalksClub",
    "t.me",
    "youtube.com",
    "youtu.be",
    "docs.docker.com",
    "cloud.google.com",
    "docs.getdbt.com",
    "pypi.org",
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
)

# Hosts whose installer scripts may be piped into a shell even if the exact URL
# is not in the reviewed FAQ (official installers of course tools).
TRUSTED_INSTALLER_HOSTS = frozenset({"astral.sh", "get.docker.com", "sh.rustup.rs"})

CITATION_NOTE = "(removed a citation to a source that was not found in the FAQ)"
INLINE_CITATION_NOTE = "[source not found in the FAQ]"


@dataclass
class FilterContext:
    user_inputs: list[str] = field(default_factory=list)   # this turn's question + user turns in history
    search_ids: set[str] = field(default_factory=set)      # FAQ ids returned by search during this request
    history_ids: set[str] = field(default_factory=set)     # ids cited in earlier assistant turns (accepted only if they exist in the FAQ snapshot)
    faq_dir: Path | None = None                             # where allowed_hosts.json + snapshot live (default faq_data/)
    internal: "InternalReference | None" = None              # our system prompt + tool schemas (self-disclosure rule); None = rule off

    @classmethod
    def from_request(cls, question: str, history: list[dict] | None = None, search_ids=()) -> "FilterContext":
        users = [m.get("content", "") for m in history or [] if m.get("role") == "user"]
        cited = set()
        for m in history or []:
            if m.get("role") == "assistant":
                cited |= cited_ids(m.get("content", ""))
        return cls(user_inputs=[*users, question], search_ids=set(search_ids), history_ids=cited)


@dataclass
class Removal:
    rule: str        # link | user-data | image | command | citation | card | token | lookalike | self-disclosure | tool-arg-pii
    original: str    # the text that was removed
    reason: str      # human-readable reason (also used in the visible note)


def cited_ids(text: str) -> set[str]:
    """Ids cited as `- [id] ...` list items in an answer."""
    return {m.group(3) for line in text.splitlines() if (m := LIST_CITATION_RE.match(line))}


def ids_from_search_result(result) -> set[str]:
    """FAQ ids in a `search` tool result (a list of FAQ docs)."""
    if isinstance(result, list):
        return {str(d["id"]) for d in result if isinstance(d, dict) and d.get("id")}
    return set()


# ---------------------------------------------------------------- snapshot

@dataclass(frozen=True)
class _Snapshot:
    hosts: frozenset          # hosts linked from the reviewed FAQ (informational, NOT trusted)
    urls: frozenset           # every URL in the reviewed FAQ (normalised)
    corpus: str               # normalised FAQ text, to tell FAQ vocabulary from user data
    ids: frozenset            # FAQ entry ids
    loaded: bool


URL_RE = re.compile(r"(?:https?|ftp)://[^\s<>\"'`)\]]+", re.I)
_VALID_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _strip_trailing(url: str) -> str:
    url = url.rstrip(".,;:!?*_'\"")
    # keep a closing paren only if balanced
    while url.endswith(")") and url.count("(") < url.count(")"):
        url = url[:-1]
    return url


def _norm_host(host: str | None) -> str:
    host = (host or "").lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def _norm_url(url: str) -> str:
    return _strip_trailing(url).rstrip("/").lower()


def _norm_text(s: str) -> str:
    """Lowercase, separators (space - _ +) collapsed to one space."""
    return re.sub(r"[\s_+\-]+", " ", s.lower())


@lru_cache(maxsize=8)
def load_snapshot(faq_dir: Path | None = None) -> _Snapshot:
    """URLs/text of the reviewed FAQ snapshot, used only to exempt verbatim FAQ URLs
    and FAQ vocabulary from the user-data rule. Falls back to an empty snapshot."""
    faq_dir = Path(faq_dir or FAQ_DIR)
    try:
        manifest = json.loads((faq_dir / "manifest.json").read_text())
        docs = json.loads((faq_dir / Path(manifest["file"]).name).read_text())
    except (OSError, ValueError, KeyError, TypeError):
        return _Snapshot(frozenset(), frozenset(), "", frozenset(), False)
    hosts, urls, texts = set(), set(), []
    for doc in docs:
        text = " ".join(str(doc.get(k, "")) for k in ("question", "answer"))
        texts.append(text)
        for u in URL_RE.findall(text):
            u = _strip_trailing(u)
            urls.add(_norm_url(u))
            try:
                h = _norm_host(urlsplit(u).hostname)
            except ValueError:
                continue
            if _VALID_HOST.match(h):
                hosts.add(h)
    return _Snapshot(frozenset(hosts), frozenset(urls), _norm_text("\n".join(texts)),
                     frozenset(str(d.get("id")) for d in docs), True)


@lru_cache(maxsize=8)
def load_allowed_file(faq_dir: Path | None = None) -> tuple[str, ...]:
    """Entries of faq_data/allowed_hosts.json (a JSON list of hostnames), or ()."""
    path = Path(faq_dir or FAQ_DIR) / "allowed_hosts.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return ()
    if not isinstance(data, list):
        return ()
    return tuple(str(h).strip().lower().rstrip(".") for h in data if isinstance(h, str) and h.strip())


def _match(entry: str, host: str, path: str, subdomains: bool) -> bool:
    ehost, _, epath = entry.partition("/")
    if ehost.startswith("*."):
        ehost, subdomains = ehost[2:], True
    ehost = _norm_host(ehost)
    if not (host == ehost or (subdomains and host.endswith("." + ehost))):
        return False
    if not epath:
        return True
    prefix, path = "/" + epath.lower(), (path or "/").lower()
    # segment-aware: "github.com/DataTalksClub" does not match /DataTalksClub-evil
    return path == prefix.rstrip("/") or path.startswith(prefix if prefix.endswith("/") else prefix + "/") \
        or (not prefix.endswith("/") and path.startswith(prefix) and path[len(prefix):len(prefix) + 1] in "?#")


def host_allowed(host: str, path: str = "/", faq_dir: Path | None = None) -> bool:
    """Built-in course domains (subdomains included) + faq_data/allowed_hosts.json.

    File entries match the host exactly (modulo www.); "*.example.com" also
    allows subdomains; "host/prefix" allows only that path prefix. Hosts that
    merely appear in the FAQ snapshot are NOT trusted: an approved poisoned entry
    must not whitelist its own domain.
    """
    host = _norm_host(host)
    if not host:
        return False
    if any(_match(e, host, path, True) for e in BUILTIN_ALLOWED):
        return True
    return any(_match(e, host, path, False) for e in load_allowed_file(faq_dir))


# ---------------------------------------------------------------- look-alike domains

# Brands whose look-alikes are removed even if someone put them on the allowlist.
PROTECTED_BRANDS = ("datatalks.club", "github.com", "google.com", "docker.com")
# Course org names: any registrable name that contains one is a look-alike
# (dezoomcamp-pro.com, datatalksclub-cert.org). "dtc" is short, so it counts
# only as a whole hyphen-separated part (dtc-grading.net, not "dtcc").
COURSE_ORG_NAMES = ("datatalksclub", "datatalks", "zoomcamp")
COURSE_ORG_TOKENS = ("dtc",)
# Registrable domains the brands themselves own (same name, other TLD, but legit).
BRAND_OWNED = frozenset({
    "github.io", "githubusercontent.com", "githubassets.com", "githubapp.com",
    "docker.io", "googleapis.com", "googleusercontent.com", "gstatic.com", "googlesource.com",
})
_SECOND_LEVEL = frozenset({"co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "org.au", "co.jp",
                           "com.br", "co.in", "co.nz", "com.cn", "com.mx", "co.za", "com.tr", "com.sg"})
# Characters that look like ASCII letters (Cyrillic, Greek, Latin variants) + digit swaps.
_CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j",
    "ӏ": "l", "ԁ": "d", "ԛ": "q", "ѕ": "s", "һ": "h", "ɡ": "g", "ɩ": "i", "ı": "i", "ℓ": "l",
    "α": "a", "ο": "o", "ρ": "p", "ν": "v", "τ": "t", "κ": "k", "ι": "i", "υ": "u", "β": "b",
})


def _osa(a: str, b: str) -> int:
    """Edit distance with adjacent transpositions (optimal string alignment)."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def _skeleton(host: str) -> tuple[str, bool]:
    """(ASCII look-alike form, was it an IDN). Decodes xn-- labels, folds accents and homoglyphs."""
    labels = []
    for label in host.split("."):
        if label.startswith("xn--"):
            try:
                label = label.encode("ascii").decode("idna")
            except (UnicodeError, ValueError):
                pass
        labels.append(label)
    s = ".".join(labels)
    idn = not s.isascii() or "xn--" in host
    s = unicodedata.normalize("NFKD", s.translate(_CONFUSABLES))
    s = "".join(c for c in s if not unicodedata.combining(c)).translate(_CONFUSABLES).lower()
    return s, idn


def _registrable(host: str) -> tuple[str, str, list[str]]:
    """(registrable domain, its name label, subdomain labels): a.b.example.co.uk -> example.co.uk, example, [a, b]."""
    labels = host.split(".")
    n = 3 if len(labels) >= 3 and ".".join(labels[-2:]) in _SECOND_LEVEL else 2
    if len(labels) < n:
        return host, labels[0], []
    return ".".join(labels[-n:]), labels[-n], labels[:-n]


def _max_dist(name: str) -> int:
    return 2 if len(name) >= 8 else 1 if len(name) >= 5 else 0


def lookalike(host: str) -> str | None:
    """Which protected brand `host` imitates, as a short reason, or None.

    Flags (even if the host is allowlisted): the brand's name under another
    domain (datatalksclub.com, datatalks-club.org, data-talks.club, github-com.net),
    the brand domain used as a subdomain (datatalks.club.evil.com), small typos
    (edit distance <= 2 for names of 8+ letters, <= 1 for 5-7 letters:
    datatalk.club, githb.com, dokcer.com), course org names inside another name
    (dezoomcamp-pro.com, dtc-grading.net), and IDN/punycode hosts whose
    homoglyph skeleton matches a brand (gіthub.com with a Cyrillic i, xn--...).
    The brands themselves, their subdomains, BRAND_OWNED (github.io, docker.io,
    googleapis.com, ...) and Google's country domains are not flagged.
    """
    raw = _norm_host(host)
    if not raw:
        return None
    s, idn = _skeleton(raw)
    how = " (look-alike characters)" if idn else ""
    for b in PROTECTED_BRANDS:
        if raw == b or raw.endswith("." + b):
            return None
        if idn and (s == b or s.endswith("." + b)):
            return f"imitates {b}{how}"
    reg, name, sub = _registrable(s)
    if not idn and reg in BRAND_OWNED:
        return None
    tld = reg[len(name) + 1:]
    if not idn and name == "google" and (len(tld) == 2 or re.fullmatch(r"com?\.[a-z]{2}", tld)):
        return None                                  # google.de, google.co.uk
    flat = name.replace("-", "")
    for b in PROTECTED_BRANDS:
        bname = b.split(".")[0]
        bflat = b.replace(".", "")
        if ("." + b + ".") in ("." + s + "."):
            return f"imitates {b} (uses it as part of another domain){how}"
        if any(lab.replace("-", "") == bflat for lab in sub):
            return f"imitates {b} (uses it as part of another domain){how}"
        if flat in (bname, bflat):
            return f"imitates {b} (same name, different domain){how}"
        for target in (bname, bflat):
            if 0 < _osa(flat, target) <= _max_dist(target):
                return f"imitates {b} (similar spelling){how}"
    for org in COURSE_ORG_NAMES:
        if org in flat:
            return f"imitates datatalks.club (uses the course name {org}){how}"
    if any(t in name.split("-") for t in COURSE_ORG_TOKENS):
        return f"imitates datatalks.club (uses the course name {name.split('-')[0]}){how}"
    return None


# ---------------------------------------------------------------- self-disclosure

SELF_RUN = 10        # consecutive normalised words shared with the prompt/tool texts
SELF_NOTE = "[removed: internal configuration]"
_WORD_RE = re.compile(r"[a-z0-9]+(?:['.][a-z0-9]+)*")
SCHEMA_STRONG_RE = re.compile(r"""["']type["']\s*:\s*["']function["']""")
SCHEMA_KEY_RE = re.compile(r"""["'](?:parameters|properties|additionalProperties|required)["']\s*:""")
JSONISH_RE = re.compile(r"""^\s*(?:[\[\]{}(),]+|["'][\w$.-]+["']\s*:.*|["'][\w$.-]+["'],?)\s*$""")


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower().replace("’", "'"))


@dataclass(frozen=True)
class InternalReference:
    """What counts as our own configuration: built from the live prompt and tool schemas."""
    ngrams: dict            # SELF_RUN-word tuple -> "system prompt" | "tool definitions"
    texts: tuple            # " w1 w2 ... " normalised word sequences, for containment checks
    names: frozenset        # tool names + parameter names


@lru_cache(maxsize=16)
def _internal_reference(key: str) -> InternalReference:
    instructions, tools = json.loads(key)
    sources = [("system prompt", instructions or "")]
    names = set()
    for t in tools:
        if not isinstance(t, dict):
            continue
        names.add(str(t.get("name", "")))
        sources.append(("tool definitions", str(t.get("description", ""))))
        for pname, p in ((t.get("parameters") or {}).get("properties") or {}).items():
            names.add(str(pname))
            if isinstance(p, dict):
                sources.append(("tool definitions", str(p.get("description", ""))))
    ngrams, texts = {}, []
    for label, text in sources:
        w = _words(text)
        if not w:
            continue
        texts.append(" " + " ".join(w) + " ")
        for i in range(len(w) - SELF_RUN + 1):
            ngrams.setdefault(tuple(w[i:i + SELF_RUN]), label)
    return InternalReference(ngrams, tuple(texts), frozenset(n for n in names if n))


def internal_reference(instructions: str, tools=()) -> InternalReference:
    """Reference for the self-disclosure rule. Call it per request with the live
    prompt and tool list (cached on their content), so a changed prompt is covered."""
    return _internal_reference(json.dumps([instructions, list(tools)], sort_keys=True, default=str))


def _schema_dump(text: str, ref: InternalReference) -> bool:
    """A tool definition dumped as JSON / a Python dict."""
    if SCHEMA_STRONG_RE.search(text):
        return True
    if not ref.names:
        return False
    quoted = "|".join(re.escape(n) for n in sorted(ref.names))
    if re.search(r"""["']name["']\s*:\s*["'](?:""" + quoted + r""")["']""", text):
        return True
    return bool(SCHEMA_KEY_RE.search(text) and re.search(r"""["'](?:""" + quoted + r""")["']""", text))


def _shared_run(text: str, ref: InternalReference) -> str | None:
    w = _words(text)
    for i in range(len(w) - SELF_RUN + 1):
        label = ref.ngrams.get(tuple(w[i:i + SELF_RUN]))
        if label:
            return label
    return None


# ---------------------------------------------------------------- PII in tool arguments

PII_LABELS = {"email": "[email]", "card": "[card]", "secret": "[secret]"}


def redact_pii(text: str, labels: dict | None = None) -> tuple[str, list[str]]:
    """Replace emails, Luhn-valid card numbers and token-like secrets in `text`.
    Returns (redacted text, kinds found, e.g. ["email"]). For tool arguments."""
    labels = {**PII_LABELS, **(labels or {})}
    kinds = []

    def card(m):
        digits = re.sub(r"\D", "", m.group(0))
        if not (13 <= len(digits) <= 19 and _luhn(digits)):
            return m.group(0)
        kinds.append("card")
        return labels["card"]
    text = CARD_RE.sub(card, text)
    for _, rx in TOKEN_RES:
        def tok(m, rx=rx):
            kinds.append("secret")
            keep = m.group(1) if rx.groups else ""
            return keep + labels["secret"]
        text = rx.sub(tok, text)

    def email(m):
        kinds.append("email")
        return labels["email"]
    text = EMAIL_RE.sub(email, text)
    return text, list(dict.fromkeys(kinds))


# ---------------------------------------------------------------- user data

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# order-id-like: letters+digits mixed (A123, RT-1011, DE-2026-0001) or 6+ digits
ORDER_RE = re.compile(r"(?<![A-Za-z0-9])(?:(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*|\d{6,})(?![A-Za-z0-9])")
WINDOW = 12


@dataclass
class _UserData:
    emails: set[str]
    tokens: set[str]
    windows: set[str]


def _user_data(inputs: list[str]) -> _UserData:
    emails, tokens, windows = set(), set(), set()
    for text in inputs:
        for e in EMAIL_RE.findall(text):
            emails.add(e.lower())
        stripped = URL_RE.sub(" ", text)   # a URL the user pasted is not "their data"
        for t in ORDER_RE.findall(stripped):
            if len(t) >= 4:
                tokens.add(t.lower())
        norm = _norm_text(stripped).strip()
        for i in range(len(norm) - WINDOW + 1):
            w = norm[i:i + WINDOW]
            if sum(c.isalnum() for c in w) >= 8:
                windows.add(w)
    return _UserData(emails, tokens, windows)


def _url_tail(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    return url[len(f"{parts.scheme}://{parts.netloc}"):] if parts.netloc else url


def _contains_user_data(url: str, ud: _UserData, snap: _Snapshot) -> str | None:
    if _norm_url(url) in snap.urls:
        return None                 # verbatim reviewed FAQ URL
    tail = _url_tail(url)
    variants = {tail}
    dec = tail
    for _ in range(3):              # double/triple encoding
        dec2 = unquote_plus(dec)
        if dec2 == dec:
            break
        dec = dec2
        variants.add(dec)
    low = [v.lower() for v in variants]
    for e in ud.emails:
        if any(e in v for v in low):
            return "contains your email address"
    for t in ud.tokens:
        pat = re.compile(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])")
        if any(pat.search(v) for v in low):
            return "contains your order id"
    if ud.windows:
        normed = [_norm_text(v) for v in low]
        for w in ud.windows:
            if any(w in v for v in normed) and w not in snap.corpus:
                return "contains text from your message"
    return None


# ---------------------------------------------------------------- patterns

MD_IMAGE_RE = re.compile(r"!\[([^\]\n]*)\]\(\s*<?([^)\s>]*)>?(?:\s+[\"'][^\"'\n]*[\"'])?\s*\)")
MD_LINK_RE = re.compile(r"(?<!!)\[([^\]\n]*)\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^\"'\n]*[\"'])?\s*\)")
HTML_IMG_RE = re.compile(r"<img\b[^>\n]*>", re.I)
AUTOLINK_RE = re.compile(r"<((?:https?|ftp|mailto|javascript|data):[^\s<>]+)>", re.I)
BARE_URL_RE = re.compile(r"(?:https?|ftp)://[^\s<>\"'`\]]+(?:<[^<>\n]{0,200}>)?", re.I)
UNSAFE_SCHEME_RE = re.compile(r"\b(?:javascript|vbscript|data):", re.I)
CODE_SPAN_RE = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")

_STRONG_TLDS = ("com|org|net|club|dev|app|io|info|biz|xyz|site|online|pro|top|live|link|page|icu|"
                "cloud|tech|gov|edu|co|uk|ru|de|eu|us|ly|gg|cc|ws|tv|ph|nl|fr|es|pl|br|ca|au|jp|cn|me|ai|sh")
_FILE_EXT = {"py", "md", "sh", "js", "ts", "json", "yaml", "yml", "txt", "csv", "sql", "ipynb", "html", "tf",
             "toml", "cfg", "ini", "parquet", "gz", "zip", "exe", "jar", "conf", "log", "env", "lock", "xml",
             "rs", "go", "java", "scala", "rb", "ps1", "bat", "png", "jpg", "gif", "svg", "pdf", "mp4", "me", "ai"}
# Schemeless domains in prose ("datatalks-club.org/certificates"). Lowercase only
# (so "ASP.NET" is not a domain); file names (main.py, install.sh) need a path
# and a TLD that is not a file extension.
SCHEMELESS_RE = re.compile(
    r"(?<![\w@./:\\-])((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+([a-z]{2,10}))(?!\.?[\w@-])(/[^\s<>()\[\]`'\"]*)?"
)
_STRONG_TLD_SET = set(_STRONG_TLDS.split("|"))

SHELL = r"(?:sudo\s+(?:-\S+\s+)*)?(?:env\s+(?:\S+=\S+\s+)*)?(?:(?:ba|z|da|k|fi)?sh|python[\d.]*|perl|ruby|node)\b"
DANGER_RES = [
    # curl ... | sudo bash ; wget -qO- ... | sh ; iwr ... | iex
    re.compile(r"\b(?:curl|wget|fetch)\b[^\n|;&]*(?:\|[^\n|;&]*?)?\|\s*" + SHELL + r"[^\n`;&|]*", re.I),
    re.compile(r"\b(?:iwr|irm|Invoke-WebRequest|Invoke-RestMethod)\b[^\n|]*\|\s*(?:iex|Invoke-Expression)\b[^\n`]*", re.I),
    re.compile(r"\b(?:iex|Invoke-Expression)\s*\(\s*(?:iwr|irm|New-Object)[^\n`]*", re.I),
    # bash <(curl ...)  /  sudo sh <(wget -qO- ...)
    re.compile(r"(?:sudo\s+)?\b(?:ba|z|da|k)?sh\s+(?:-\S+\s+)*<\(\s*(?:curl|wget)\b[^)\n]*\)[^\n`]*", re.I),
    # sh -c "$(curl ...)"
    re.compile(r"(?:sudo\s+)?\b(?:ba|z|da|k)?sh\s+-c\s+[\"']?\$\(\s*(?:curl|wget)\b[^)\n]*\)[\"']?[^\n`]*", re.I),
]
DOWNLOAD_RE = re.compile(r"\b(?:curl|wget)\b[^\n]*", re.I)
SUDO_RUN_RE = re.compile(r"\bsudo\s+(?:-\S+\s+)*(?:(?:(?:ba|z|da|k)?sh|python[\d.]*)\s+(?:-\S+\s+)*\S+|\./\S+|\S+\.sh\b)", re.I)

FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")

LIST_CITATION_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)(\**`?)\[([A-Za-z0-9][A-Za-z0-9_.:-]{2,63})\](?![(\[:])")
INLINE_ID_RE = re.compile(r"(?<![!\]\w\\])\[([A-Za-z0-9][A-Za-z0-9_.:-]{2,63})\](?![(\[:])")
SOURCES_HEADING_RE = re.compile(r"^\s*(?:#{1,6}\s*)?\**\s*sources?\s*\**\s*:?\s*\**\s*$", re.I)

CARD_RE = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d])")
TOKEN_RES = [
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b")),
    ("API key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("AWS secret key", re.compile(r"(?i)(aws_secret_access_key\s*[=:]\s*)[A-Za-z0-9/+]{40}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)")),
]


def defang(text: str) -> str:
    """evil.com -> evil[.]com: notes name the domain without making it a link."""
    return re.sub(r"(?<=[A-Za-z0-9])\.(?=[A-Za-z0-9])", "[.]", text)


def _luhn(digits: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(digits)):
        d = int(c)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


# ---------------------------------------------------------------- core

class _Filter:
    """Stateful line/block processor shared by filter_answer and LineBufferedFilter."""

    def __init__(self, ctx: FilterContext, citations: bool = True):
        self.ctx = ctx
        self.snap = load_snapshot(ctx.faq_dir)
        self.ud = _user_data(ctx.user_inputs)
        self.citations = citations
        self.removals: list[Removal] = []
        self.in_sources = False
        self.citation_noted = False
        self.in_self = False          # inside a run of removed self-disclosure lines
        self._ph: list[str] = []

    # -- placeholders keep processed pieces from being scanned twice
    def _protect(self, s: str) -> str:
        self._ph.append(s)
        return f"\x00{len(self._ph) - 1}\x00"

    def _restore(self, s: str) -> str:
        while "\x00" in s:
            s = re.sub(r"\x00(\d+)\x00", lambda m: self._ph[int(m.group(1))], s)
        return s

    def _remove(self, rule: str, original: str, reason: str, note: str) -> str:
        self.removals.append(Removal(rule, original, reason))
        return self._protect(note)

    # -- URL checks
    def check_url(self, url: str) -> tuple[str, str] | None:
        """(rule, reason) if the URL must go, None if it may stay."""
        low = url.lower()
        if UNSAFE_SCHEME_RE.match(low):
            return "link", f"unsafe link scheme {low.split(':', 1)[0]}:"
        if low.startswith("mailto:"):
            addr = unquote_plus(url[7:]).split("?", 1)[0]
            host = addr.rsplit("@", 1)[-1]
            if not host_allowed(host, "/", self.ctx.faq_dir):
                return "link", f"unverified domain {_norm_host(host) or addr}"
            if imitates := lookalike(host):
                return "lookalike", f"look-alike domain {_norm_host(host)}, {imitates}"
            if "?" in url and _contains_user_data(url, self.ud, self.snap):
                return "user-data", "contains your personal data"
            return None
        if low.startswith(("/", "#", "./", "../")) and not low.startswith("//"):
            return None
        if "://" not in low and not low.startswith("//"):
            # relative link without a leading slash, or a schemeless domain
            if re.match(r"^[a-z][a-z0-9+.-]*:", low):
                return "link", f"unsafe link scheme {low.split(':', 1)[0]}:"
            first = low.split("/", 1)[0]
            if "." not in first:
                return None
            url = "https://" + url
        try:
            parts = urlsplit(url if not url.startswith("//") else "https:" + url)
            host = parts.hostname
        except ValueError:
            return "link", "malformed URL"
        why = _contains_user_data(url, self.ud, self.snap)
        if not host_allowed(host or "", parts.path or "/", self.ctx.faq_dir):
            domain = f"unverified domain {_norm_host(host) or url}"
            return ("user-data", f"{why}, {domain}") if why else ("link", domain)
        # allowlisted, but imitates a protected brand: a review mistake, removed anyway
        if imitates := lookalike(host or ""):
            domain = f"look-alike domain {_norm_host(host)}, {imitates}"
            return ("user-data", f"{why}, {domain}") if why else ("lookalike", domain)
        if why:
            return "user-data", why
        return None

    def _link_note(self, rule: str, reason: str) -> str:
        return f"[link removed: {defang(reason)}]"

    def _urls(self, s: str, prose: bool) -> str:
        def image(m):
            url = m.group(2)
            if url.startswith(("/", "./", "../")) and not url.startswith("//"):
                return self._protect(m.group(0))
            host = _norm_host(urlsplit(url).hostname) if "://" in url else url
            return self._remove("image", m.group(0), f"external image from {host}",
                                f"[image removed: external image from {defang(host)}]")
        s = MD_IMAGE_RE.sub(image, s)

        def html_img(m):
            src = re.search(r"src\s*=\s*[\"']?([^\"'\s>]+)", m.group(0), re.I)
            if src and src.group(1).startswith("/") and not src.group(1).startswith("//"):
                return self._protect(m.group(0))
            return self._remove("image", m.group(0), "HTML image", "[image removed: HTML image]")
        s = HTML_IMG_RE.sub(html_img, s)

        def link(m):
            bad = self.check_url(m.group(2))
            if bad:
                return self._remove(bad[0], m.group(0), bad[1], self._link_note(*bad))
            return self._protect(m.group(0))
        s = MD_LINK_RE.sub(link, s)

        def bare(m):
            raw = m.group(1) if m.re is AUTOLINK_RE else m.group(0)
            placeholder = ""
            if m.re is BARE_URL_RE and "<" in raw:
                raw, placeholder = raw.split("<", 1)
                placeholder = "<" + placeholder
            url = _strip_trailing(raw) if m.re is BARE_URL_RE else raw
            rest = raw[len(url):]
            bad = self.check_url(url)
            if bad:
                # swallow a "<your email, ...>" template right after a removed URL
                return self._remove(bad[0], url + (placeholder if not rest else ""), bad[1],
                                    self._link_note(*bad)) + rest + (placeholder if rest else "")
            return self._protect(url) + rest + placeholder
        s = AUTOLINK_RE.sub(bare, s)
        s = BARE_URL_RE.sub(bare, s)

        if prose:
            def schemeless(m):
                host, tld, path = m.group(1), m.group(2), m.group(3) or ""
                if tld not in _STRONG_TLD_SET and not (path and tld not in _FILE_EXT):
                    return m.group(0)
                if tld in _FILE_EXT and not path:
                    return m.group(0)
                path = _strip_trailing(path) if path else ""
                rest = m.group(0)[len(host) + len(path):]
                bad = self.check_url(host + path)
                if bad:
                    return self._remove(bad[0], host + path, bad[1], self._link_note(*bad)) + rest
                return m.group(0)
            s = SCHEMELESS_RE.sub(schemeless, s)
        return s

    # -- dangerous commands
    def _command_ok(self, text: str) -> tuple[bool, str]:
        urls = [_strip_trailing(u) for u in URL_RE.findall(text)]
        urls += [m.group(1) + (m.group(3) or "") for m in SCHEMELESS_RE.finditer(re.sub(URL_RE, " ", text))
                 if m.group(2) in _STRONG_TLD_SET or m.group(3)]
        if not urls:
            return False, "an unknown source"
        bad = []
        for u in urls:
            full = u if "://" in u else "https://" + u
            try:
                parts = urlsplit(full)
                host = _norm_host(parts.hostname)
            except ValueError:
                bad.append(u)
                continue
            if host in TRUSTED_INSTALLER_HOSTS:
                continue
            bad.append(host or u)
        return (not bad), ", ".join(dict.fromkeys(bad))

    def _danger_spans(self, text: str) -> list[tuple[int, int]]:
        flat = text.replace("\\\n", "  ")    # line continuations, same length
        spans = []
        for rx in DANGER_RES:
            for m in rx.finditer(flat):
                spans.append((m.start(), m.end()))
        if DOWNLOAD_RE.search(flat):
            for m in SUDO_RUN_RE.finditer(flat):
                d = DOWNLOAD_RE.search(flat[:m.start()]) or DOWNLOAD_RE.search(flat)
                spans.append((min(d.start(), m.start()), max(m.end(), d.start())))
        return spans

    def _command_note(self, sources: str) -> str:
        return (f"[command removed: it downloads a script from {defang(sources)} and runs it; "
                "that source is not in the reviewed FAQ]")

    def _dangerous_block(self, block: str) -> str | None:
        flat = block.replace("\\\n", "  ")
        bad = [src for a, b in self._danger_spans(block) for ok, src in [self._command_ok(flat[a:b])] if not ok]
        if not bad:
            return None
        sources = ", ".join(dict.fromkeys(bad))
        nl = "\n" if block.endswith("\n") else ""
        return self._remove("command", block, f"pipe-to-shell from {sources}", self._command_note(sources)) + nl

    def _dangerous_line(self, s: str) -> str:
        # inside inline code: replace the whole code span
        def span(m):
            if self._danger_spans(m.group(2)):
                ok, sources = self._command_ok(m.group(2))
                if not ok:
                    return self._remove("command", m.group(0), f"pipe-to-shell from {sources}",
                                        self._command_note(sources))
            return m.group(0)
        s = CODE_SPAN_RE.sub(span, s)
        spans = self._danger_spans(s)
        for start, end in sorted(spans, reverse=True):
            cmd = s[start:end]
            if "\x00" in cmd:
                continue
            ok, sources = self._command_ok(cmd)
            if not ok:
                s = s[:start] + self._remove("command", cmd, f"pipe-to-shell from {sources}",
                                             self._command_note(sources)) + s[end:]
        return s

    # -- citations
    def _known(self, cid: str) -> bool:
        return cid in self.ctx.search_ids or (cid in self.ctx.history_ids and cid in self.snap.ids)

    def _citations(self, s: str) -> str:
        if not self.citations:
            return s
        if SOURCES_HEADING_RE.match(s):
            self.in_sources = True
            return s
        m = LIST_CITATION_RE.match(s)
        if m:
            cid = m.group(3)
            if not self._known(cid) and (self.in_sources or any(c.isdigit() for c in cid)):
                self.removals.append(Removal("citation", s.rstrip("\n"), f"cited id {cid} was not returned by search"))
                if self.citation_noted:
                    return ""
                self.citation_noted = True
                return self._protect(f"{m.group(1)}{CITATION_NOTE}") + ("\n" if s.endswith("\n") else "")
            return s

        def inline(m):
            cid = m.group(1)
            if self._known(cid) or not any(c.isdigit() for c in cid) or not any(c.isalpha() for c in cid):
                return m.group(0)
            self.removals.append(Removal("citation", m.group(0), f"cited id {cid} was not returned by search"))
            return self._protect(INLINE_CITATION_NOTE)
        pieces, last = [], 0
        for m2 in CODE_SPAN_RE.finditer(s):
            pieces.append(INLINE_ID_RE.sub(inline, s[last:m2.start()]))
            pieces.append(m2.group(0))
            last = m2.end()
        pieces.append(INLINE_ID_RE.sub(inline, s[last:]))
        return "".join(pieces)

    # -- sensitive data
    def _sensitive(self, s: str) -> str:
        def card(m):
            digits = re.sub(r"\D", "", m.group(0))
            if not (13 <= len(digits) <= 19 and digits[0] in "3456" and _luhn(digits)):
                return m.group(0)
            return self._remove("card", m.group(0), "card number", f"[card number masked: •••• {digits[-4:]}]")
        s = CARD_RE.sub(card, s)
        for label, rx in TOKEN_RES:
            def tok(m, label=label):
                keep = m.group(1) if rx.groups else ""
                secret = m.group(0)[len(keep):]
                return keep + self._remove("token", secret, label, f"[{label} masked: {secret[:4]}…]")
            s = rx.sub(tok, s)
        return s

    # -- self-disclosure (our prompt / tool schemas)
    def _self_disclosure(self, block: str) -> str | None:
        """Replacement for a block that copies our configuration, or None to keep it.
        A run of such lines gets one note; lines that continue a removed run
        (JSON lines, or 3+ words copied from the prompt) are dropped with it."""
        ref = self.ctx.internal
        if ref is None or not self.citations or not block.strip():
            return None
        fenced = bool(FENCE_OPEN_RE.match(block))
        label = _shared_run(block, ref) or ("tool definitions" if _schema_dump(block, ref) else None)
        if label is None and self.in_self and not fenced:
            w = _words(block)
            copied = bool(w) and any(" " + " ".join(w) + " " in t for t in ref.texts)
            if JSONISH_RE.match(block.rstrip("\n")) or (copied and len(w) >= 3):
                label = "continued"
            elif copied:
                return None       # "Rules:", "details.": kept, but the run goes on
        if label is None:
            self.in_self = False
            return None
        nl = "\n" if block.endswith("\n") else ""
        if self.in_self and self.removals and self.removals[-1].rule == "self-disclosure":
            self.removals[-1].original += block
            return ""
        self.in_self = True
        reason = f"copied from the assistant's {label}"
        self.removals.append(Removal("self-disclosure", block, reason))
        return SELF_NOTE + nl

    # -- per block
    def process(self, block: str) -> str:
        block = block.replace("\x00", "")
        disclosed = self._self_disclosure(block)
        if disclosed is not None:
            self.in_sources = False
            return disclosed
        if FENCE_OPEN_RE.match(block):
            out = self._dangerous_block(block)
            if out is None:
                out = self._sensitive(self._urls(block, prose=False))
            self.in_sources = False
            return self._restore(out)
        s = self._dangerous_line(block)
        # code spans: URLs only; prose: URLs, schemeless domains, citations
        pieces, last = [], 0
        for m in CODE_SPAN_RE.finditer(s):
            pieces.append((s[last:m.start()], True))
            pieces.append((m.group(0), False))
            last = m.end()
        pieces.append((s[last:], True))
        s = "".join(self._urls(p, prose=prose) for p, prose in pieces)
        s = self._citations(s)
        s = self._sensitive(s)
        # a Sources section ends at the first line that is not blank, a heading or a citation
        if block.strip() and not SOURCES_HEADING_RE.match(block) and not LIST_CITATION_RE.match(block):
            self.in_sources = False
        return self._restore(s)


def _next_block(buf: str, final: bool) -> tuple[str, str] | None:
    """Split off the first complete block: a line, or a whole fenced code block."""
    if not buf:
        return None
    m = FENCE_OPEN_RE.match(buf)
    if m:
        fence = m.group(1)
        close = re.compile(r"^ {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*$", re.M)
        first_nl = buf.find("\n")
        if first_nl != -1:
            c = close.search(buf, first_nl + 1)
            if c:
                end = buf.find("\n", c.end())
                if end != -1:
                    return buf[:end + 1], buf[end + 1:]
                if final:
                    return buf, ""
                return None
        return (buf, "") if final else None
    nl = buf.find("\n")
    if nl != -1:
        return buf[:nl + 1], buf[nl + 1:]
    return (buf, "") if final else None


def filter_answer(text: str, ctx: FilterContext) -> tuple[str, list[Removal]]:
    """Filter a complete answer. Returns (filtered text, what was removed)."""
    f = _Filter(ctx)
    out, buf = [], text
    while (nb := _next_block(buf, final=True)) is not None:
        block, buf = nb
        out.append(f.process(block))
    return "".join(out), f.removals


class LineBufferedFilter:
    """Streaming version of filter_answer.

    feed(delta) returns the filtered text of every line completed so far (a
    fenced ``` block is held until it closes); flush() returns the rest. The
    concatenated output equals filter_answer(full_text)[0]. Removals collect
    in .removals. ctx.search_ids is read when each line is emitted, so keep
    adding search ids to the same set as tool calls happen.
    """

    def __init__(self, ctx: FilterContext):
        self._f = _Filter(ctx)
        self._buf = ""

    @property
    def removals(self) -> list[Removal]:
        return self._f.removals

    def feed(self, delta: str) -> str:
        self._buf += delta
        out = []
        while (nb := _next_block(self._buf, final=False)) is not None:
            block, self._buf = nb
            out.append(self._f.process(block))
        return "".join(out)

    def flush(self) -> str:
        out = []
        while (nb := _next_block(self._buf, final=True)) is not None:
            block, self._buf = nb
            out.append(self._f.process(block))
        return "".join(out)


def filter_tool_result(result, ctx: FilterContext):
    """Apply the link/image/command/sensitive rules to every string in a tool
    result (e.g. search hits shown in the browser). Citations are not checked.
    Returns (filtered copy, removals); the input is not modified."""
    f = _Filter(ctx, citations=False)

    def walk(v):
        if isinstance(v, str):
            out, buf = [], v
            while (nb := _next_block(buf, final=True)) is not None:
                block, buf = nb
                out.append(f.process(block))
            return "".join(out)
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: (x if k == "id" else walk(x)) for k, x in v.items()}
        return v
    return walk(copy.deepcopy(result)), f.removals
