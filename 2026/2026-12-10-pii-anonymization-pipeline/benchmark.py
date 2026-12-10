"""CPU benchmark for German behavioral-therapy STT PII anonymization."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from rich.console import Console
from rich.table import Table

from pii_anonymization.detectors import GlinerPiiDetector, PiiranhaDetector, PresidioSpacyDetector
from pii_anonymization.german_rules import Span
from pii_anonymization.proxy import SessionPIIProxy, merge_spans

console = Console()


def load_dataset(path: str = "data/therapy_de_stt.json") -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def span_matches_gold(gold_text: str, text: str, detected: list[Span]) -> bool:
    """Check whether a gold PII string is covered by any detected span."""
    g_lower = gold_text.lower()
    # Find all occurrences of gold_text in text; at least one must overlap a detected span
    for span in detected:
        s_lower = span.text.lower()
        if g_lower in s_lower or s_lower in g_lower:
            # Avoid trivial 1-2 char accidental matches
            if len(s_lower) >= 3 or s_lower == g_lower:
                return True
    return False


def check_preserved_terms(must_preserve: list[str], detected: list[Span]) -> list[str]:
    """Return any clinical/therapy terms that were mistakenly redacted."""
    broken: list[str] = []
    for term in must_preserve:
        t_lower = term.lower()
        for span in detected:
            s_lower = span.text.lower()
            if t_lower in s_lower or (len(s_lower) >= 4 and s_lower in t_lower):
                broken.append(f"{term} (matched '{span.text}' as {span.entity_type})")
                break
    return broken


def evaluate_detector(detector, dataset: list[dict]) -> dict:
    # Warmup run
    _ = detector.detect(dataset[0]["text"])

    latencies_ms: list[float] = []
    total_gold = 0
    total_caught = 0
    missed_details: list[str] = []
    clinical_fp_details: list[str] = []
    no_pii_fp_count = 0
    no_pii_total = 0

    for item in dataset:
        text = item["text"]
        t0 = time.perf_counter()
        raw_spans = detector.detect(text)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(dt_ms)

        spans = merge_spans(raw_spans)

        # Recall on gold PII
        for ent in item["entities"]:
            total_gold += 1
            if span_matches_gold(ent["text"], text, spans):
                total_caught += 1
            else:
                missed_details.append(f"[{item['id']}] {ent['type']}: '{ent['text']}'")

        # Over-redaction of clinical terms
        broken = check_preserved_terms(item.get("must_preserve", []), spans)
        for b in broken:
            clinical_fp_details.append(f"[{item['id']}] {b}")

        # False positives on pure therapy utterances with zero PII
        if item["category"] == "no_pii":
            no_pii_total += 1
            if spans:
                no_pii_fp_count += len(spans)
                for s in spans:
                    clinical_fp_details.append(
                        f"[{item['id']}] NO_PII FP: '{s.text}' ({s.entity_type})"
                    )

    latencies_sorted = sorted(latencies_ms)
    p50 = statistics.median(latencies_sorted)
    p95 = latencies_sorted[min(len(latencies_sorted) - 1, int(len(latencies_sorted) * 0.95))]
    mean_ms = statistics.mean(latencies_sorted)
    recall = (total_caught / total_gold * 100.0) if total_gold else 100.0

    return {
        "name": detector.name,
        "recall_pct": recall,
        "caught": total_caught,
        "total_gold": total_gold,
        "clinical_fps": len(clinical_fp_details),
        "no_pii_fps": no_pii_fp_count,
        "mean_ms": mean_ms,
        "p50_ms": p50,
        "p95_ms": p95,
        "missed": missed_details,
        "fp_details": clinical_fp_details,
    }


def demo_swap_back(detector) -> None:
    console.rule("[bold cyan]End-to-End Inline Proxy + Streaming Swap-Back Demo")
    proxy = SessionPIIProxy(detector.detect)

    user_turn_1 = (
        "Ich hatte gestern wieder Streit mit meiner Schwester Anna in Tübingen "
        "und mein Chef Herr Kowalski bei Siemens macht mich fertig."
    )
    redacted_1, _ = proxy.redact(user_turn_1)
    console.print(f"[bold]User input:[/bold]      {user_turn_1}")
    console.print(f"[bold]Sent to OpenAI:[/bold]  {redacted_1}")

    # Simulate OpenAI streaming reply using the exact placeholders
    simulated_openai_chunks = [
        "Das klingt sehr ",
        "belastend. ",
        "Wie hat ",
        "[PER",
        "SON_1]",
        " reagiert, als ihr in ",
        "[ORT",
        "_1] gestritten habt? ",
        "Und was genau hat ",
        "[PERSON_2]",
        " bei [ORG_1] gesagt?",
    ]
    restored = "".join(proxy.restore_stream(simulated_openai_chunks))
    console.print(f"[bold]OpenAI raw:[/bold]      {''.join(simulated_openai_chunks)}")
    console.print(f"[bold]Shown to user:[/bold]   {restored}")

    # Export for evals (vault cleared)
    proxy.clear_vault()
    console.print(f"[bold]Eval log (vault cleared):[/bold] {redacted_1}")


def main() -> None:
    dataset = load_dataset()
    console.print(f"Loaded [bold]{len(dataset)}[/bold] German therapy STT test utterances.\n")

    detectors = []
    for label, factory in [
        ("Option A (Presidio + spaCy)", lambda: PresidioSpacyDetector()),
        ("Option B1 (GLiNER PyTorch CPU)", lambda: GlinerPiiDetector(use_onnx=False)),
        ("Option B2 (GLiNER ONNX INT8)", lambda: GlinerPiiDetector(use_onnx=True)),
        ("Option C (Piiranha CPU)", lambda: PiiranhaDetector()),
    ]:
        t0 = time.perf_counter()
        try:
            console.print(f"Loading {label}...")
            det = factory()
            load_s = time.perf_counter() - t0
            console.print(f"  Loaded in {load_s:.1f}s")
            detectors.append((det, load_s))
        except Exception as exc:
            console.print(f"  [red]Skipped {label}: {exc}[/red]")

    results = []
    for det, load_s in detectors:
        res = evaluate_detector(det, dataset)
        res["load_s"] = load_s
        results.append(res)

    table = Table(title="German Therapy STT PII Benchmark (CPU-Only)")
    table.add_column("Detector", style="bold")
    table.add_column("PII Recall", justify="right")
    table.add_column("Missed", justify="right")
    table.add_column("Clinical/NoPII FPs", justify="right")
    table.add_column("p50 (ms)", justify="right")
    table.add_column("p95 (ms)", justify="right")
    table.add_column("Load (s)", justify="right")

    for r in results:
        table.add_row(
            r["name"],
            f"{r['recall_pct']:.1f}% ({r['caught']}/{r['total_gold']})",
            str(r["total_gold"] - r["caught"]),
            str(r["clinical_fps"]),
            f"{r['p50_ms']:.1f}",
            f"{r['p95_ms']:.1f}",
            f"{r['load_s']:.1f}",
        )

    console.print()
    console.print(table)

    for r in results:
        console.print(f"\n[bold]{r['name']}[/bold]")
        if r["missed"]:
            console.print("  [yellow]Missed PII:[/yellow] " + ", ".join(r["missed"]))
        else:
            console.print("  [green]Missed PII: None![/green]")
        if r["fp_details"]:
            console.print("  [red]False positives:[/red] " + ", ".join(r["fp_details"]))
        else:
            console.print("  [green]False positives on clinical/no-PII: None![/green]")

    # Run swap-back demo with the highest-recall detector
    if detectors:
        best_idx = max(range(len(results)), key=lambda i: (results[i]["recall_pct"], -results[i]["p50_ms"]))
        demo_swap_back(detectors[best_idx][0])


if __name__ == "__main__":
    main()
