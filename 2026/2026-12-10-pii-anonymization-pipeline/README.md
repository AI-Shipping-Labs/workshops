# Building a CPU-Only PII Anonymization Pipeline with a Coding Agent

[Follow the workshop on AI Shipping Labs](https://aishippinglabs.com/events/71/freestyle-workshop-december-7-2026).

Build a CPU-only pipeline that redacts personal data from German therapy
transcripts before they reach a language model. The same placeholders stay
consistent across turns, including German genitive forms. The proxy restores
original values in the streamed reply and clears the in-memory mapping before
exporting the redacted transcript for evaluation.

## Architecture

The model and the exporter receive redacted text. The rehydrator looks up
original values in the session vault before showing the reply.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/pii-flow-dark.svg">
  <img alt="Only redacted text reaches OpenAI or the eval exporter, and the reply rehydrator looks up original values in the session vault." src="diagrams/pii-flow.svg">
</picture>

## Prerequisites

Set up the workshop environment before running the examples.

- Python 3.12 and `uv`.
- Internet access for the first download of the model weights.
- The German spaCy model for the Presidio benchmark.

## Run locally

From the workshop directory, install the package and dependencies.

```bash
uv sync
```

Install the German spaCy model if you plan to run the Presidio benchmark.

```bash
uv pip install https://github.com/explosion/spacy-models/releases/download/de_core_news_lg-3.8.0/de_core_news_lg-3.8.0-py3-none-any.whl
```

## Code overview

The code separates detection, redaction, and evaluation.

- [German rules](src/pii_anonymization/german_rules.py) detect structured PII and German nationality forms.
- [Detectors](src/pii_anonymization/detectors.py) wrap GLiNER, Presidio with spaCy, and Piiranha.
- [Session proxy](src/pii_anonymization/proxy.py) links aliases, restores streamed replies, and clears the vault.
- [Benchmark data](data/therapy_de_stt.json) contains 15 synthetic German therapy utterances.

## Tests and benchmarks

Run the 12 multi-turn consistency tests from the workshop directory.

```bash
uv run --with pytest pytest -v tests/test_multiturn_consistency.py
```

Run the detector benchmark, stress test, and end-to-end demo from the same directory.

```bash
uv run python benchmark.py
uv run python stress_test.py
uv run python test_user_case.py
```

The benchmark uses 37 annotated PII spans across 15 synthetic utterances on a
Ryzen 5 3600. The latency figures are p50 and p95.

- GLiNER with PyTorch and German regex caught 37 of 37 spans with no false positives, at 120.3 ms and 148.4 ms.
- Presidio with German spaCy and regex caught 34 of 37 spans with one false positive, at 10.3 ms and 85.3 ms.
- Piiranha with German regex caught 17 of 37 spans with no false positives, at 112.0 ms and 127.3 ms.
- GLiNER with ONNX INT8 caught 13 of 37 spans with no false positives, at 69.0 ms and 79.7 ms.

The [stress test](stress_test.py) caught 20 of 20 spans with no false
positives. The [consistency tests](tests/test_multiturn_consistency.py)
cover aliases, German inflection, noisy transcripts, and isolation between
sessions.

## Deployment considerations

Ask a qualified data protection professional to review any real deployment.
The examples in this workshop use synthetic text. In a real deployment,
check your providers' handling of voice and text data. Review retention
for the session vault and the evaluation logs.
