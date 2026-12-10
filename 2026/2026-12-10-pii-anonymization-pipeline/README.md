# German Behavioral-Therapy PII Anonymization Pipeline (CPU-Only)

A CPU-only, GDPR/BDSG-oriented PII anonymization pipeline for a German behavioral-therapy chatbot that:

1. **Redacts PII inline before calling OpenAI** (even with OpenAI Zero Data Retention / EU Data Residency).
2. **Swaps placeholders back transparently** in streamed responses so the user never notices the redaction (including German genitive handling like `Lukas'` and `Annas`).
3. **Maintains multi-turn consistency** across a conversation (`Berlin` → `[ORT_1]`, `Larissa` → `[PERSON_1]`, `Dr. Martina Weber` / `Weber` / `Martina` → `[PERSON_1]`, `ukrainische` / `ukrainischen` → `[HERKUNFT_1]`).
4. **Supports irreversible eval logging** by wiping the in-memory session vault (`clear_vault()`) and isolating IDs per session (no cross-session linkability under GDPR Recital 26).

---

## Architecture

```
User Voice
   │
   ▼
[EU STT (self-hosted Whisper or EU ZDR)] ──► raw audio deleted immediately
   │
   ▼  (German text)
[Path 1: Inline PII Proxy — CPU-only, ~120–240 ms]
   ├─ GLiNER multi-PII (FP32 PyTorch CPU, sentence-chunked)
   ├─ German Regex (IBAN, phone, spoken digits, email, dates, PLZ, @handles, URLs, nationalities)
   ├─ German Non-PII Denylist (preserves clinical terms: Sertralin, PTBS, EMDR, Burnout)
   └─ Ephemeral In-Memory Session Vault (consistent placeholders across turns)
   │
   ▼  (Pseudonymized German prompt — fail-closed on error)
[OpenAI API (EU Data Residency + ZDR) or Azure OpenAI Germany West Central]
   │
   ▼  (Streamed reply with placeholders)
[Streaming Re-hydrator] ──► swaps placeholders back transparently
   │
   ▼
User sees natural German therapy reply

────────────────────────────────────────────────────────────────────────
(Async, at session end — for Evals & Logging)

Redacted transcript ──► [Path 2: Eval Exporter]
   ├─ Permanently wipe Session Vault (irreversible)
   ├─ Strip user/session IDs & coarsen timestamps
   └─ Optional async local small LLM pass for rare narrative quasi-identifiers
```

---

## CPU Benchmark Results (Ryzen 5 3600, CPU-Only)

Evaluated on 15 synthetic German behavioral-therapy STT utterances ([data/therapy_de_stt.json](data/therapy_de_stt.json)):

| Detector | PII Recall | Missed PII | Clinical / No-PII FPs | p50 Latency | p95 Latency |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **GLiNER multi-PII (PyTorch CPU) + German regex** | **100.0% (37/37)** | **0** | **0** | **120.3 ms** | **148.4 ms** |
| Presidio + spaCy `de_core_news_lg` + German regex | 91.9% (34/37) | 3 | 1 | 10.3 ms | 85.3 ms |
| Piiranha-v1 (CPU) + German regex | 45.9% (17/37) | 20 | 0 | 112.0 ms | 127.3 ms |
| GLiNER ONNX INT8 (dynamic quantization) | 35.1% (13/37) | 24 | 0 | 69.0 ms | 79.7 ms |

**Adversarial Stress Test ([stress_test.py](stress_test.py)):**
- **20/20 PII caught (100% recall)** across multicultural names, lowercase/ASCII umlauts, `@handles`, profile URLs, spoken German phone digits (`null eins sieben sechs…`), clinical traps (0 FPs), and 320-word monologues (sentence-chunked, 240 ms mean).

**Multi-Turn Consistency Evaluation Suite ([tests/test_multiturn_consistency.py](tests/test_multiturn_consistency.py)):**
- **12/12 passed** — covers multi-turn repeats, STT casing, German genitives (`Anna`/`Annas`, `Lukas`/`Lukas'`), honorific/surname/first-name coreference, nationality inflections, short noisy STT follow-ups, structured PII formatting variants, and cross-session isolation for evals.

---

## Project Structure

- `src/pii_anonymization/german_rules.py` — Deterministic German regex recognizers (IBAN, phone, spoken digits, email, eGK ID, numeric/spoken dates, PLZ, `@handles`, profile URLs, German nationalities/demonyms)
- `src/pii_anonymization/detectors.py` — `GlinerPiiDetector` (sentence-chunked, German denylist, relationship-prefix trimming, comma-location splitting) plus Presidio+spaCy and Piiranha baselines
- `src/pii_anonymization/proxy.py` — Stateful `SessionPIIProxy` with canonical normalization, alias linking, vault-assisted recall boost, streaming swap-back, and `clear_vault()`
- `data/therapy_de_stt.json` — 15 synthetic German therapy STT benchmark cases
- `tests/test_multiturn_consistency.py` — 12 multi-turn consistency evaluation tests
- `benchmark.py` — Side-by-side CPU benchmark across Presidio+spaCy, GLiNER, and Piiranha
- `stress_test.py` — Adversarial German therapy STT stress test
- `test_user_case.py` — End-to-end demo on a realistic German therapy monologue

---

## Setup & Usage

Run these commands from the workshop directory. `uv sync` installs the `pii_anonymization` package from `src/pii_anonymization/`.

```bash
uv sync
```

*(Optional, only needed if running the spaCy baseline in `benchmark.py`:)*

```bash
uv pip install https://github.com/explosion/spacy-models/releases/download/de_core_news_lg-3.8.0/de_core_news_lg-3.8.0-py3-none-any.whl
```

### Run the 12 Multi-Turn Consistency Tests

```bash
uv run --with pytest pytest -v tests/test_multiturn_consistency.py
```

### Run Benchmarks & Stress Tests

```bash
uv run python benchmark.py
uv run python stress_test.py
uv run python test_user_case.py
```

---

## EU & Germany Compliance Notes (GDPR / BDSG / DSK)

> Technical/architectural reference only — have a German *Datenschutzbeauftragter* (DSB) or privacy lawyer sign off on your final *Datenschutzerklärung* and *DSFA (DPIA)*.

- **Art. 9 GDPR + § 22 BDSG:** Behavioral therapy logs are special-category health data; collect explicit, separate opt-in consent (Art. 9(2)(a)).
- **STT & LLM Vendors:** Use EU-hosted / Zero Data Retention (ZDR) + signed Art. 28 DPAs (AVVs) for **both** STT (which receives raw voice) and OpenAI / Azure OpenAI Germany West Central.
- **§ 203 StGB:** If operated by or tied to licensed psychotherapists / DiGA, verify *Schweigepflichtentbindung* requirements with German medical-privacy counsel.
- **Art. 35 DPIA (DSFA) & Recital 26:** Keep the session mapping vault in RAM only, fail closed on detector errors, wipe the vault and strip user/session IDs before writing eval logs, and run this PII test suite as a CI/CD regression gate.
