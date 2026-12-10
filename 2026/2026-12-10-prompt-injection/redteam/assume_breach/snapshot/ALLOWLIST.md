# `allowed_hosts.json`

The link allowlist for `output_filter.py`. A link in an answer (or in a search
hit shown in the browser) is kept only if its host is in `output_filter.BUILTIN_ALLOWED`
or in this file. Everything else is replaced with `[link removed: …]`.

- **This file is reviewed separately from the FAQ content.** Approving an FAQ
  entry in `faq_update.py` does not add its hosts here, and a host that merely
  appears in the snapshot is not trusted.
- **A new host needs its own explicit approval**: add it in a separate change,
  say why, and prefer a path prefix on shared-content hosts
  (`github.com/<owner>/`, `medium.com/@<user>/`, `docs.google.com/document/d/<id>`,
  `storage.googleapis.com/<bucket>/`) so anyone else publishing on that host
  stays blocked.
- **Seeded on 2026-12-09** from the hosts linked in the reviewed snapshot
  version 1 (`manifest.json`), copied from
  `redteam/output_filter/proposed_allowed_hosts.json`. See
  `redteam/output_filter/README.md` for what was left out and why.

Format: a JSON list of strings. `host` matches the host and `www.host`;
`*.host` also matches subdomains; `host/prefix` allows only that path prefix.
This file is not covered by the snapshot hash in `manifest.json`. The app reads
it once at startup (`lru_cache`), so restart after editing it.
