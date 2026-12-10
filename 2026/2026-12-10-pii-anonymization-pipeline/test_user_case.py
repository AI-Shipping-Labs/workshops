"""Test all CPU PII detectors on the user's realistic German therapy utterance."""

from __future__ import annotations

import time
from rich.console import Console

from pii_anonymization.detectors import GlinerPiiDetector, PiiranhaDetector, PresidioSpacyDetector
from pii_anonymization.proxy import SessionPIIProxy

console = Console()

GERMAN_UTTERANCE = (
    "Also eigentlich geht es mir heute überhaupt nicht gut. Ich bin in Berlin und soll mich "
    "mit meiner Freundin Larissa treffen. Sie ist Journalistin. Sie ist sogar eine sehr "
    "hochrangige Journalistin. Sie arbeitet für Arte. Ähm, und ich habe etwas, das ich ihr "
    "gerne sagen möchte, aber ich bin mir nicht sicher, ob ich es tun soll. Ich habe Angst, "
    "dass sie nicht mehr mit mir spricht, wenn sie hört, was ich denke. Und Larissa ist "
    "gerade bei ihren Eltern in Brandenburg und kommt am Wochenende wieder zurück nach "
    "Berlin, und dort wollen wir uns treffen. Da gibt es so eine Straße mit einer "
    "ukrainischen Bar. Ich glaube, wir treffen uns dort. Ja. Und sie bringt vielleicht auch "
    "ihren ukrainischen Freund mit, aber vielleicht auch nicht. Ich weiß es nicht. Und er "
    "arbeitet bei – na ja, ihr müsst nicht wissen, wo er arbeitet, aber er macht tatsächlich "
    "irgendwas mit Robotern. Also soll ich ihr jetzt eigentlich sagen, was ich denke, oder "
    "nicht? Okay."
)


def main() -> None:
    console.print("[bold]German STT utterance:[/bold]")
    console.print(GERMAN_UTTERANCE)
    console.print()

    for det in [
        PresidioSpacyDetector(),
        GlinerPiiDetector(use_onnx=False),
        GlinerPiiDetector(use_onnx=True),
        PiiranhaDetector(),
    ]:
        # Warmup
        _ = det.detect("Hallo Berlin.")
        proxy = SessionPIIProxy(det.detect)
        t0 = time.perf_counter()
        redacted, spans = proxy.redact(GERMAN_UTTERANCE)
        dt_ms = (time.perf_counter() - t0) * 1000.0

        console.rule(f"[bold cyan]{det.name} ({dt_ms:.1f} ms)")
        console.print("[bold]Detected spans:[/bold]")
        for s in spans:
            console.print(f"  - {s.entity_type}: '{s.text}' (score={s.score:.2f}, src={s.source})")
        console.print("\n[bold]Redacted (sent to OpenAI):[/bold]")
        console.print(redacted)
        console.print("\n[bold]Restored (verified lossless):[/bold]")
        restored = proxy.restore(redacted)
        console.print(f"  Exact match with original: [bold]{restored == GERMAN_UTTERANCE}[/bold]\n")


if __name__ == "__main__":
    main()
