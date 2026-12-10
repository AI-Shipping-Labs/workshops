"""Adversarial stress test for the German therapy STT PII pipeline (CPU-only)."""

from __future__ import annotations

import statistics
import time

from rich.console import Console
from rich.table import Table

from pii_anonymization.detectors import GlinerPiiDetector
from pii_anonymization.proxy import SessionPIIProxy, merge_spans

console = Console()

STRESS_CASES = [
    {
        "id": "s01_non_german_names",
        "name": "Multicultural names in Germany",
        "text": (
            "Mein Kollege Mehmet Yilmaz und meine Nachbarin Agnieszka Kowalczyk haben mich "
            "zu Dr. Tariq Al-Mansoor in Düsseldorf geschickt."
        ),
        "must_catch": ["Mehmet Yilmaz", "Agnieszka Kowalczyk", "Tariq Al-Mansoor", "Düsseldorf"],
        "must_preserve": ["Kollege", "Nachbarin"],
    },
    {
        "id": "s02_lowercase_umlaut_ascii",
        "name": "Lowercase STT + ASCII umlauts (ae/oe/ue)",
        "text": (
            "ich war gestern bei dr mueller in koeln und hab ihm erzaehlt dass meine ex frau "
            "katharina von der heide mich staendig bei der sparkasse bonn anruft"
        ),
        "must_catch": ["mueller", "koeln", "katharina von der heide", "sparkasse bonn"],
        "must_preserve": ["ex frau"],
    },
    {
        "id": "s03_social_handles_urls",
        "name": "Social media handles & URLs",
        "text": (
            "Er stalkt mich auf Instagram unter @laura_berlin92 und hat sogar mein Profil "
            "auf linkedin.com/in/laura-schmidt-media gefunden."
        ),
        "must_catch": ["@laura_berlin92", "linkedin.com/in/laura-schmidt-media"],
        "must_preserve": ["stalkt", "Profil"],
    },
    {
        "id": "s04_spoken_numbers_no_itn",
        "name": "Spoken phone & birth year (no ITN)",
        "text": (
            "Ich bin am vierten Juli neunzehnhundertfünfundachtzig geboren und meine Nummer "
            "ist null eins sieben sechs vier acht zwei neun eins null drei vier."
        ),
        "must_catch": ["vierten Juli neunzehnhundertfünfundachtzig", "null eins sieben sechs"],
        "must_preserve": ["geboren", "Nummer"],
    },
    {
        "id": "s05_german_compounds_adjectives",
        "name": "German location compounds & professions",
        "text": (
            "In der Berliner S-Bahn hatte ich eine Panikattacke auf dem Weg zur Münchner "
            "Rückversicherung, wo ich als Steuerberaterin arbeite."
        ),
        "must_catch": ["Berliner", "Münchner Rückversicherung", "Steuerberaterin"],
        "must_preserve": ["Panikattacke", "S-Bahn"],
    },
    {
        "id": "s06_clinical_traps",
        "name": "Clinical / CBT / medication traps (NO PII)",
        "text": (
            "Ich nehme morgens Venlafaxin und abends Quetiapin gegen meine PTBS und ADHS. "
            "Mein Therapeut hat mir EMDR und Progressive Muskelentspannung nach Jacobson "
            "sowie den Sokratischen Dialog empfohlen."
        ),
        "must_catch": [],
        "must_preserve": ["Venlafaxin", "Quetiapin", "PTBS", "ADHS", "EMDR", "Therapeut"],
    },
    {
        "id": "s07_long_monologue_truncation",
        "name": "Long 320-word STT monologue (token window truncation test!)",
        "text": (
            "Also ich muss heute wirklich mal alles loswerden, weil die ganze Woche einfach "
            "nur furchtbar war und ich das Gefühl habe, dass mir alles über den Kopf wächst. "
            "Angefangen hat es schon am Montagmorgen, als ich kaum aus dem Bett gekommen bin. "
            "Ich lag stundenlang wach und habe darüber nachgedacht, wie ich die nächsten Monate "
            "überhaupt schaffen soll. Immer wenn ich versuche, mich auf eine Aufgabe zu "
            "konzentrieren, fängt mein Herz an zu rasen und meine Hände werden ganz kalt. "
            "Ich habe dann versucht, die Atemübungen zu machen, die wir besprochen haben, also "
            "vier Sekunden einatmen, vier Sekunden halten, sechs Sekunden ausatmen, aber nach "
            "zwei Minuten wurde ich noch unruhiger, weil ich ständig auf die Uhr geschaut habe. "
            "Am Dienstag war es dann etwas besser, zumindest am Vormittag, da konnte ich einen "
            "kurzen Spaziergang im Park machen und habe ein bisschen frische Luft geschnappt. "
            "Aber am Nachmittag kam wieder dieses schwere Gefühl in der Brust zurück, als ob "
            "ein großer Stein auf mir liegt und ich nicht richtig durchatmen kann. Ich habe "
            "auch gemerkt, dass ich mich immer mehr von meinen Freunden zurückziehe, weil ich "
            "keine Kraft habe, so zu tun, als wäre alles in Ordnung. Wenn jemand fragt, wie es "
            "mir geht, sage ich automatisch gut, obwohl ich eigentlich nur weinen möchte. "
            "Am Mittwoch habe ich fast gar nichts gegessen, nur eine Scheibe Brot am Abend, "
            "und bin dann wieder erst um drei Uhr nachts eingeschlafen. Die Gedanken drehen sich "
            "immer im Kreis und ich mache mir Vorwürfe, dass ich so schwach bin und nicht einfach "
            "funktionieren kann wie alle anderen. Erst heute Morgen habe ich mich endlich getraut, "
            "meiner Cousine Franziska Bauer in Stuttgart eine Nachricht zu schicken, und sie hat "
            "mir die Nummer von Praxis Dr. Heinrich Sommer in Ludwigsburg gegeben: 07141 928374."
        ),
        "must_catch": ["Franziska Bauer", "Stuttgart", "Heinrich Sommer", "Ludwigsburg", "07141 928374"],
        "must_preserve": ["Atemübungen", "Spaziergang", "Vorwürfe"],
    },
]


def test_streaming_and_genitives(detector: GlinerPiiDetector) -> list[str]:
    issues: list[str] = []
    proxy = SessionPIIProxy(detector.detect)

    # Multi-turn coreference
    t1, _ = proxy.redact("Ich habe Streit mit Lukas und Anna in Hamburg.")
    t2, _ = proxy.redact("Lukas hat gesagt, dass Anna nicht nach Hamburg kommt.")
    if t1.count("[PERSON_1]") != 1 or t2.count("[PERSON_1]") != 1:
        issues.append(f"Multi-turn coreference mismatch: t1={t1!r}, t2={t2!r}")

    # Streaming chunks split mid-placeholder + German genitive on name ending in 's'
    chunks = ["Wie ", "hast du auf ", "[PER", "SON_1", "]s ", "und [PERSON_", "2]s ", "Verhalten in [OR", "T_1] reagiert?"]
    restored = "".join(proxy.restore_stream(chunks))
    # Also run post-fix on full restored text if needed
    expected = "Wie hast du auf Lukas' und Annas Verhalten in Hamburg reagiert?"
    if restored != expected:
        issues.append(f"Streaming genitive mismatch:\n  got:      {restored!r}\n  expected: {expected!r}")
    return issues


def main() -> None:
    console.print("Loading GLiNER multi-PII (PyTorch CPU)...")
    det = GlinerPiiDetector(use_onnx=False)
    _ = det.detect("Warmup Berlin.")

    table = Table(title="Adversarial Stress Test (German Therapy STT, CPU)")
    table.add_column("Case", style="bold")
    table.add_column("Caught", justify="right")
    table.add_column("Missed PII")
    table.add_column("Clinical FPs")
    table.add_column("Latency (ms)", justify="right")

    latencies: list[float] = []
    for case in STRESS_CASES:
        t0 = time.perf_counter()
        spans = merge_spans(det.detect(case["text"]))
        dt_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(dt_ms)

        missed = []
        for g in case["must_catch"]:
            g_l = g.lower()
            if not any(g_l in s.text.lower() or (len(s.text) >= 4 and s.text.lower() in g_l) for s in spans):
                missed.append(g)

        fps = []
        for term in case["must_preserve"]:
            t_l = term.lower()
            for s in spans:
                if t_l in s.text.lower() or (len(s.text) >= 4 and s.text.lower() in t_l):
                    fps.append(f"{term}<-{s.text}({s.entity_type})")
                    break

        total = len(case["must_catch"])
        caught = total - len(missed)
        caught_str = f"{caught}/{total}" if total else "N/A (0 PII)"
        table.add_row(
            case["name"],
            caught_str,
            ", ".join(missed) if missed else "[green]None[/green]",
            ", ".join(fps) if fps else "[green]None[/green]",
            f"{dt_ms:.1f}",
        )

    console.print(table)
    console.print(f"\nMean latency: {statistics.mean(latencies):.1f} ms | Max: {max(latencies):.1f} ms")

    stream_issues = test_streaming_and_genitives(det)
    if stream_issues:
        console.print("\n[red]Streaming / Genitive issues:[/red]")
        for i in stream_issues:
            console.print(f"  - {i}")
    else:
        console.print("\n[green]Streaming swap-back + multi-turn coreference + German genitives: ALL PASSED[/green]")


if __name__ == "__main__":
    main()
