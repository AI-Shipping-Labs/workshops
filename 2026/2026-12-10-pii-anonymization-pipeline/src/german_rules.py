"""Deterministic German PII regex recognizers (fast, zero-ML, CPU-friendly)."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    entity_type: str
    text: str
    score: float = 1.0
    source: str = "regex"


GERMAN_MONTHS = (
    r"Januar|Februar|März|Maerz|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember"
)
GERMAN_ORDINALS = (
    r"ersten|zweiten|dritten|vierten|fünften|sechsten|siebten|siebenten|achten|neunten|zehnten|"
    r"elften|zwölften|dreizehnten|vierzehnten|fünfzehnten|sechzehnten|siebzehnten|achtzehnten|"
    r"neunzehnten|zwanzigsten|einundzwanzigsten|zweiundzwanzigsten|dreiundzwanzigsten|"
    r"vierundzwanzigsten|fünfundzwanzigsten|sechsundzwanzigsten|siebenundzwanzigsten|"
    r"achtundzwanzigsten|neunundzwanzigsten|dreißigsten|einunddreißigsten"
)

# Common German nationality / demonym stems (inflected adjectives & nouns — GDPR Art. 9 sensitive)
GERMAN_DEMONYM_ROOTS = (
    r"ukrainisch|russisch|polnisch|türkisch|syrisch|afghanisch|iranisch|irakisch|"
    r"deutsch|französisch|italienisch|spanisch|portugiesisch|griechisch|kroatisch|"
    r"serbisch|bosnisch|rumänisch|bulgarisch|ungarisch|tschechisch|slowakisch|"
    r"österreichisch|schweizerisch|niederländisch|holländisch|belgisch|dänisch|"
    r"schwedisch|norwegisch|finnisch|britisch|englisch|irisch|schottisch|"
    r"amerikanisch|kanadisch|brasilianisch|mexikanisch|argentinisch|"
    r"chinesisch|japanisch|koreanisch|indisch|vietnamesisch|thailändisch|"
    r"israelisch|palästinensisch|arabisch|ägyptisch|marokkanisch|tunesisch|"
    r"nigerianisch|äthiopisch|eritreisch|georgisch|armenisch|kasachisch|belarussisch"
)
GERMAN_DEMONYM_NOUNS = (
    r"Ukrainer(?:in|innen)?|Russ(?:e|en|in|innen)|Pol(?:e|en|in|innen)|"
    r"Türk(?:e|en|in|innen)|Syrer(?:in|innen)?|Afghan(?:e|en|in|innen)|"
    r"Iraner(?:in|innen)?|Iraker(?:in|innen)?|Franzos(?:e|en)|Französin(?:nen)?|"
    r"Italiener(?:in|innen)?|Spanier(?:in|innen)?|Griech(?:e|en|in|innen)|"
    r"Kroat(?:e|en|in|innen)|Serb(?:e|en|in|innen)|Rumän(?:e|en|in|innen)|"
    r"Amerikaner(?:in|innen)?|Chines(?:e|en|in|innen)|Inder(?:in|innen)?|"
    r"Israeli(?:s)?|Araber(?:in|innen)?"
)

GERMAN_SPOKEN_DIGITS = r"(?:null|eins|ein|zwo|zwei|drei|vier|fünf|sechs|sieben|acht|neun)"

GERMAN_PATTERNS: list[tuple[str, re.Pattern[str], float]] = [
    # Email
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        0.99,
    ),
    # Social media handles (@username)
    (
        "PERSON",
        re.compile(r"(?<!\w)@[A-Za-z0-9_.-]{3,32}\b"),
        0.95,
    ),
    # Profile URLs (linkedin, instagram, facebook, x/twitter, etc.)
    (
        "ID",
        re.compile(
            r"\b(?:https?://)?(?:www\.)?(?:linkedin\.com/in/|instagram\.com/|facebook\.com/|x\.com/|twitter\.com/)[A-Za-z0-9_.-]+/?",
            re.IGNORECASE,
        ),
        0.96,
    ),
    # German IBAN (DE + 20 digits, optional spaces)
    (
        "IBAN",
        re.compile(r"\bDE\d{2}(?:\s?\d{4}){4}\s?\d{2}\b"),
        0.99,
    ),
    # German phone numbers (+49 / 0049 / 015x-017x / landline with area code)
    (
        "PHONE",
        re.compile(
            r"(?<!\w)(?:\+49|0049|0)[\s./-]?(?:1[567]\d|[2-9]\d{1,4})[\s./-]?\d{3,4}[\s./-]?\d{2,5}(?!\w)"
        ),
        0.95,
    ),
    # Spoken German phone digit sequences (5+ consecutive spoken digits, e.g. "null eins sieben sechs ...")
    (
        "PHONE",
        re.compile(
            rf"\b{GERMAN_SPOKEN_DIGITS}(?:\s+{GERMAN_SPOKEN_DIGITS}){{4,}}\b",
            re.IGNORECASE,
        ),
        0.92,
    ),
    # German Versichertennummer (eGK: 1 letter + 9 digits)
    (
        "ID",
        re.compile(r"\b[A-Z]\d{9}\b"),
        0.90,
    ),
    # Numeric German date DD.MM.YYYY or DD.MM.YY
    (
        "DATE",
        re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:19|20)\d{2}\b"),
        0.95,
    ),
    # Written/spoken German date: "14. März 1989" or "dritten Mai 2022"
    (
        "DATE",
        re.compile(
            rf"\b(?:(?:0?[1-9]|[12]\d|3[01])\.|(?:{GERMAN_ORDINALS}))\s+(?:{GERMAN_MONTHS})(?:\s+(?:19|20)\d{{2}})?\b",
            re.IGNORECASE,
        ),
        0.92,
    ),
    # German 5-digit PLZ followed by a capitalized city name (or preceded by comma/street)
    (
        "LOCATION",
        re.compile(r"\b(?:0[1-9]|[1-9]\d)\d{3}\b(?=\s+[A-ZÄÖÜ][a-zäöüß]+)"),
        0.85,
    ),
    # German nationality/demonym adjectives & nouns (e.g. "ukrainischen", "Ukrainerin")
    (
        "NATIONALITY",
        re.compile(
            rf"\b(?:(?:{GERMAN_DEMONYM_ROOTS})(?:e|en|er|es|em)?|(?:{GERMAN_DEMONYM_NOUNS}))\b",
            re.IGNORECASE,
        ),
        0.92,
    ),
]


def detect_german_regex(text: str) -> list[Span]:
    """Run deterministic German regex patterns over text."""
    spans: list[Span] = []
    for entity_type, pattern, score in GERMAN_PATTERNS:
        for match in pattern.finditer(text):
            spans.append(
                Span(
                    start=match.start(),
                    end=match.end(),
                    entity_type=entity_type,
                    text=match.group(0),
                    score=score,
                    source="regex",
                )
            )
    return spans
