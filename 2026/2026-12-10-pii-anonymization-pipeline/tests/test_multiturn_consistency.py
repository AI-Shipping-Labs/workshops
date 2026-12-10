"""12 multi-turn consistency evaluation cases for the German therapy PII proxy."""

from __future__ import annotations

import pytest

from pii_anonymization.detectors import GlinerPiiDetector
from pii_anonymization.proxy import SessionPIIProxy


@pytest.fixture(scope="module")
def detector() -> GlinerPiiDetector:
    det = GlinerPiiDetector(use_onnx=False)
    _ = det.detect("Warmup Berlin.")
    return det


def test_01_city_consistent_across_three_turns(detector: GlinerPiiDetector) -> None:
    """Berlin mentioned in turns 1, 2, 3 must always map to [ORT_1]."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Ich bin heute in Berlin und fühle mich total überfordert.")
    r2, _ = proxy.redact("In Berlin finde ich einfach keine Ruhe.")
    r3, _ = proxy.redact("Vielleicht sollte ich Berlin am Wochenende verlassen.")

    assert "[ORT_1]" in r1 and "Berlin" not in r1
    assert "[ORT_1]" in r2 and "Berlin" not in r2
    assert "[ORT_1]" in r3 and "Berlin" not in r3
    assert "[ORT_2]" not in r1 + r2 + r3


def test_02_stt_case_variations_consistent(detector: GlinerPiiDetector) -> None:
    """Capitalized, lowercase, and uppercase STT variants of Berlin must share [ORT_1]."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Ich wohne in Berlin.")
    r2, _ = proxy.redact("gestern war es in berlin wieder extrem laut")
    r3, _ = proxy.redact("BERLIN macht mich manchmal wahnsinnig.")

    assert "[ORT_1]" in r1
    assert "[ORT_1]" in r2 and "berlin" not in r2.lower()
    assert "[ORT_1]" in r3 and "berlin" not in r3.lower()
    assert "[ORT_2]" not in r2 + r3


def test_03_german_genitive_anna_annas(detector: GlinerPiiDetector) -> None:
    """Anna and Annas across turns map to [PERSON_1] and [PERSON_1]s and restore cleanly."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Ich hatte Streit mit meiner Schwester Anna.")
    r2, _ = proxy.redact("Annas Reaktion hat mich sehr verletzt.")

    assert "[PERSON_1]" in r1 and "Anna" not in r1
    assert "[PERSON_1]s" in r2 and "Anna" not in r2
    assert proxy.restore("Wie gehst du mit [PERSON_1]s Reaktion um?") == (
        "Wie gehst du mit Annas Reaktion um?"
    )


def test_04_genitive_name_ending_in_s_streaming(detector: GlinerPiiDetector) -> None:
    """Lukas + streamed OpenAI genitive [PERSON_1]s restores cleanly to Lukas'."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Mein Partner Lukas hat sich seit gestern nicht gemeldet.")
    r2, _ = proxy.redact("Lukas' Schweigen macht mir große Angst.")

    assert "[PERSON_1]" in r1 and "Lukas" not in r1
    assert "[PERSON_1]" in r2 and "Lukas" not in r2

    chunks = ["Warum ", "macht dir ", "[PER", "SON_1]", "s Schweigen ", "so große Angst?"]
    restored = "".join(proxy.restore_stream(chunks))
    assert restored == "Warum macht dir Lukas' Schweigen so große Angst?"


def test_05_honorific_plus_surname_coreference(detector: GlinerPiiDetector) -> None:
    """'Herr Kowalski' in turn 1 and 'Kowalski' in turn 2 must map to the same [PERSON_1]."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Mein Chef Herr Kowalski hat mich vor allen kritisiert.")
    r2, _ = proxy.redact("Ich habe Angst, dass Kowalski mich nächste Woche wieder bloßstellt.")

    assert "[PERSON_1]" in r1 and "Kowalski" not in r1
    assert "[PERSON_1]" in r2 and "Kowalski" not in r2
    assert "[PERSON_2]" not in r1 + r2


def test_06_full_name_to_surname_and_firstname(detector: GlinerPiiDetector) -> None:
    """'Dr. Martina Weber' -> 'Weber' -> 'Martina' across 3 turns share [PERSON_1]."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Ich war früher bei Dr. Martina Weber in Behandlung.")
    r2, _ = proxy.redact("Weber hat mir damals gute Übungen gezeigt.")
    r3, _ = proxy.redact("Manchmal vermisse ich die Gespräche mit Martina.")

    assert "[PERSON_1]" in r1 and "Weber" not in r1 and "Martina" not in r1
    assert "[PERSON_1]" in r2 and "Weber" not in r2
    assert "[PERSON_1]" in r3 and "Martina" not in r3
    assert "[PERSON_2]" not in r1 + r2 + r3


def test_07_multiple_cities_stay_distinct_and_ordered(detector: GlinerPiiDetector) -> None:
    """Three distinct cities keep stable, distinct IDs even when repeated in reverse order."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Ich pendle zwischen Berlin, Brandenburg und München.")
    r2, _ = proxy.redact("In München bin ich gestresst, in Brandenburg entspannt, in Berlin einsam.")

    assert "[ORT_1]" in r1 and "[ORT_2]" in r1 and "[ORT_3]" in r1
    assert r2.index("[ORT_3]") < r2.index("[ORT_2]") < r2.index("[ORT_1]")
    for city in ("Berlin", "Brandenburg", "München"):
        assert city not in r1 and city not in r2


def test_08_larissa_berlin_arte_multiturn(detector: GlinerPiiDetector) -> None:
    """User's realistic Larissa/Berlin/Arte/Brandenburg/ukrainisch scenario across 3 turns."""
    proxy = SessionPIIProxy(detector.detect)
    t1 = (
        "Ich bin in Berlin und soll mich mit meiner Freundin Larissa treffen. "
        "Sie ist Journalistin und arbeitet für Arte."
    )
    t2 = (
        "Larissa ist gerade in Brandenburg und kommt am Wochenende nach Berlin zurück. "
        "Wir treffen uns in einer ukrainischen Bar."
    )
    t3 = (
        "Vielleicht bringt Larissa ihren ukrainischen Freund mit. "
        "Als Journalistin bei Arte ist sie oft sehr direkt."
    )

    r1, _ = proxy.redact(t1)
    r2, _ = proxy.redact(t2)
    r3, _ = proxy.redact(t3)

    # Consistent IDs across all 3 turns
    assert "[ORT_1]" in r1 and "[ORT_1]" in r2  # Berlin
    assert "[PERSON_1]" in r1 and "[PERSON_1]" in r2 and "[PERSON_1]" in r3  # Larissa
    assert "[BERUF_1]" in r1 and "[BERUF_1]" in r3  # Journalistin
    assert "[ORG_1]" in r1 and "[ORG_1]" in r3  # Arte
    assert "[ORT_2]" in r2  # Brandenburg
    assert "[HERKUNFT_1]" in r2 and "[HERKUNFT_1]" in r3  # ukrainischen

    for secret in ("Berlin", "Larissa", "Journalistin", "Arte", "Brandenburg", "ukrainisch"):
        assert secret.lower() not in (r1 + r2 + r3).lower()


def test_09_short_noisy_stt_followup_vault_recall(detector: GlinerPiiDetector) -> None:
    """Very short lowercase STT follow-ups still catch previously seen session entities."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Ich mache mir große Sorgen wegen Larissa und ihrer Arbeit bei Arte.")
    r2, _ = proxy.redact("und larissa?")
    r3, _ = proxy.redact("wegen arte halt")

    assert "[PERSON_1]" in r1 and "[PERSON_1]" in r2 and "larissa" not in r2.lower()
    assert "[ORG_1]" in r1 and "[ORG_1]" in r3 and "arte" not in r3.lower()


def test_10_nationality_inflections_consistent(detector: GlinerPiiDetector) -> None:
    """Inflected German nationality adjectives (ukrainische / ukrainischen / ukrainischer) share [HERKUNFT_1]."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Wir gehen in eine ukrainische Bar.")
    r2, _ = proxy.redact("Sie bringt ihren ukrainischen Freund mit.")
    r3, _ = proxy.redact("Ein ukrainischer Bekannter war auch dabei.")

    assert "[HERKUNFT_1]" in r1 and "[HERKUNFT_1]" in r2 and "[HERKUNFT_1]" in r3
    assert "[HERKUNFT_2]" not in r1 + r2 + r3


def test_11_structured_pii_consistent_across_turns(detector: GlinerPiiDetector) -> None:
    """Email and German phone number repeated with different spacing keep the same placeholder."""
    proxy = SessionPIIProxy(detector.detect)
    r1, _ = proxy.redact("Meine Mail ist markus.baumann@gmx.de und Telefon 0176 48291034.")
    r2, _ = proxy.redact("Falls was ist, einfach an markus.baumann@gmx.de oder 0176-48291034.")

    assert "[EMAIL_1]" in r1 and "[EMAIL_1]" in r2
    assert "[TELEFON_1]" in r1 and "[TELEFON_1]" in r2
    assert "[EMAIL_2]" not in r2 and "[TELEFON_2]" not in r2


def test_12_cross_session_isolation_for_evals(detector: GlinerPiiDetector) -> None:
    """Separate sessions have isolated vaults so eval logs cannot be linked across sessions."""
    session_a = SessionPIIProxy(detector.detect)
    ra, _ = session_a.redact("Ich wohne in München und treffe mich mit Anna in Berlin.")
    # In Session A: München=[ORT_1], Berlin=[ORT_2]
    assert "[ORT_1]" in ra and "[ORT_2]" in ra
    session_a.clear_vault()
    # After clearing vault, restoration is impossible (irreversible for evals)
    assert session_a.restore(ra) == ra

    # Session B starts fresh: Berlin is now [ORT_1] (not [ORT_2]) — zero cross-session state
    session_b = SessionPIIProxy(detector.detect)
    rb, _ = session_b.redact("Ich bin heute in Berlin.")
    assert "[ORT_1]" in rb and "[ORT_2]" not in rb
