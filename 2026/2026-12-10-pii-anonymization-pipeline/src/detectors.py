"""CPU-only German PII detectors for benchmarking."""

from __future__ import annotations

import re
from pathlib import Path

from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import NlpEngineProvider

from src.german_rules import Span, detect_german_regex

PRESIDIO_LABEL_MAP = {
    "PERSON": "PERSON",
    "LOCATION": "LOCATION",
    "ORG": "ORG",
    "ORGANIZATION": "ORG",
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "IBAN_CODE": "IBAN",
    "DATE_TIME": "DATE",
}


class PresidioSpacyDetector:
    """Option A: Microsoft Presidio + spaCy de_core_news_lg + German regex."""

    name = "Option A: Presidio + spaCy (de_core_news_lg)"

    def __init__(self) -> None:
        config = {
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "de", "model_name": "de_core_news_lg"}],
        }
        nlp_engine = NlpEngineProvider(nlp_configuration=config).create_engine()
        self._analyzer = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=["de"])

    def detect(self, text: str) -> list[Span]:
        spans = detect_german_regex(text)
        results = self._analyzer.analyze(
            text=text,
            language="de",
            entities=["PERSON", "LOCATION", "EMAIL_ADDRESS", "PHONE_NUMBER", "IBAN_CODE", "DATE_TIME"],
            score_threshold=0.35,
        )
        for r in results:
            mapped = PRESIDIO_LABEL_MAP.get(r.entity_type, r.entity_type)
            spans.append(
                Span(
                    start=r.start,
                    end=r.end,
                    entity_type=mapped,
                    text=text[r.start : r.end],
                    score=r.score,
                    source="presidio_spacy",
                )
            )
        # Also pull spaCy ORG directly (Presidio's default German config skips ORG)
        doc = self._analyzer.nlp_engine.nlp["de"](text)
        for ent in doc.ents:
            if ent.label_ == "ORG":
                spans.append(
                    Span(
                        start=ent.start_char,
                        end=ent.end_char,
                        entity_type="ORG",
                        text=ent.text,
                        score=0.75,
                        source="spacy_org",
                    )
                )
        return spans


GLINER_LABELS = [
    "person",
    "organization",
    "location",
    "street address",
    "postal code",
    "date of birth",
    "date",
    "phone number",
    "email",
    "iban",
    "profession",
    "job title",
    "nationality",
]

GLINER_LABEL_MAP = {
    "person": "PERSON",
    "organization": "ORG",
    "location": "LOCATION",
    "street address": "LOCATION",
    "postal code": "LOCATION",
    "date of birth": "DATE",
    "date": "DATE",
    "phone number": "PHONE",
    "email": "EMAIL",
    "iban": "IBAN",
    "profession": "PROFESSION",
    "job title": "PROFESSION",
    "nationality": "NATIONALITY",
}

# German pronouns, relative time expressions, and generic common places that are NOT PII
GERMAN_NON_PII_DENYLIST: dict[str, set[str]] = {
    "PERSON": {
        "ich", "du", "er", "sie", "es", "wir", "ihr",
        "mich", "mir", "dich", "dir", "ihn", "ihm", "uns", "euch", "ihnen",
        "man", "jemand", "niemand",
        "therapeut", "therapeutin", "mein therapeut", "meine therapeutin",
        "psychotherapeut", "psychotherapeutin", "arzt", "ärztin", "mein arzt",
        "chef", "chefin", "mein chef", "partner", "partnerin", "freund", "freundin",
    },
    "DATE": {
        "heute", "gestern", "morgen", "vorgestern", "übermorgen",
        "morgens", "mittags", "abends", "nachts", "wochenende",
        "montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag",
    },
    "LOCATION": {
        "supermarkt", "bett", "zuhause", "daheim", "arbeit", "büro",
        "autobahn", "praxis", "klinik", "krankenhaus", "schule", "wohnung", "straße",
    },
    "PROFESSION": {
        "therapeut", "therapeutin", "psychotherapeut", "psychotherapeutin",
        "arzt", "ärztin", "chef", "chefin", "partner", "partnerin",
        "freund", "freundin", "schwester", "bruder", "mutter", "vater", "eltern",
    },
}


POSSESSIVE_PREFIX_RE = re.compile(
    r"^(?:mein|meine|meinem|meiner|meinen|dein|deine|sein|seine|ihr|ihre|ihren|unser|unsere)\s+",
    re.IGNORECASE,
)

# Leading German relationship prefixes that GLiNER occasionally attaches to a PERSON span
PERSON_RELATION_PREFIX_RE = re.compile(
    r"^(?:(?:mein|meine|meinem|meiner|meinen|sein|seine|ihr|ihre|ihren|unser|unsere)\s+)?"
    r"(?:partner|partnerin|freund|freundin|chef|chefin|schwester|bruder|mutter|vater|"
    r"sohn|tochter|cousin|cousine|kollege|kollegin|nachbar|nachbarin|therapeut|therapeutin|"
    r"psychotherapeut|psychotherapeutin|arzt|ärztin|lehrer|lehrerin|ex-frau|ex-mann|ex frau|ex mann)\s+",
    re.IGNORECASE,
)


class GlinerPiiDetector:
    """Option B: GLiNER multi-PII + German regex (PyTorch CPU or ONNX INT8)."""

    def __init__(
        self,
        model_id: str = "urchade/gliner_multi_pii-v1",
        use_onnx: bool = False,
        onnx_dir: str = ".cache/gliner_onnx",
        threshold: float = 0.4,
    ) -> None:
        from gliner import GLiNER

        self._threshold = threshold
        self._use_onnx = use_onnx
        if use_onnx:
            self.name = "Option B2: GLiNER multi-PII (ONNX INT8) + German regex"
            onnx_path = Path(onnx_dir)
            quant_file = onnx_path / "model_quantized.onnx"
            if not quant_file.exists():
                onnx_path.mkdir(parents=True, exist_ok=True)
                base_model = GLiNER.from_pretrained(model_id)
                base_model.export_to_onnx(str(onnx_path), quantize=True)
            self._model = GLiNER.from_pretrained(
                str(onnx_path),
                load_onnx_model=True,
                onnx_model_file="model_quantized.onnx",
                load_tokenizer=True,
            )
        else:
            self.name = "Option B1: GLiNER multi-PII (PyTorch CPU) + German regex"
            self._model = GLiNER.from_pretrained(model_id)

    def _chunk_text(self, text: str, max_chars: int = 900) -> list[tuple[int, str]]:
        """Split long STT monologues on sentence boundaries to avoid DeBERTa token truncation."""
        if len(text) <= max_chars:
            return [(0, text)]
        import re

        chunks: list[tuple[int, str]] = []
        start = 0
        while start < len(text):
            end = min(len(text), start + max_chars)
            if end < len(text):
                # Prefer cutting at sentence boundary
                split_match = list(re.finditer(r"[.!?]\s+", text[start:end]))
                if split_match:
                    end = start + split_match[-1].end()
                else:
                    space_idx = text.rfind(" ", start, end)
                    if space_idx > start + max_chars // 2:
                        end = space_idx + 1
            chunks.append((start, text[start:end]))
            start = end
        return chunks

    def detect(self, text: str) -> list[Span]:
        spans = detect_german_regex(text)
        for offset, chunk in self._chunk_text(text):
            preds = self._model.predict_entities(chunk, GLINER_LABELS, threshold=self._threshold)
            for p in preds:
                mapped = GLINER_LABEL_MAP.get(p["label"], p["label"].upper())
                span_start = offset + p["start"]
                span_end = offset + p["end"]
                span_text = text[span_start:span_end]

                # Trim leading relationship words from PERSON spans (e.g. "Mein Partner Lukas" -> "Lukas")
                if mapped == "PERSON":
                    m = PERSON_RELATION_PREFIX_RE.match(span_text)
                    if m:
                        span_start += m.end()
                        span_text = text[span_start:span_end]

                norm_check = POSSESSIVE_PREFIX_RE.sub("", span_text.strip()).lower()
                if not span_text.strip() or norm_check in GERMAN_NON_PII_DENYLIST.get(mapped, set()):
                    continue

                # Split comma-separated LOCATION lists (e.g. "Berlin, Brandenburg") into individual spans
                if mapped == "LOCATION" and "," in span_text and not any(ch.isdigit() for ch in span_text):
                    sub_cursor = span_start
                    for part in span_text.split(","):
                        stripped = part.strip()
                        if stripped and stripped.lower() not in GERMAN_NON_PII_DENYLIST.get("LOCATION", set()):
                            p_start = text.find(stripped, sub_cursor, span_end)
                            if p_start != -1:
                                spans.append(
                                    Span(
                                        start=p_start,
                                        end=p_start + len(stripped),
                                        entity_type="LOCATION",
                                        text=stripped,
                                        score=float(p["score"]),
                                        source="gliner_onnx" if self._use_onnx else "gliner",
                                    )
                                )
                        sub_cursor += len(part) + 1
                    continue

                spans.append(
                    Span(
                        start=span_start,
                        end=span_end,
                        entity_type=mapped,
                        text=span_text.strip(),
                        score=float(p["score"]),
                        source="gliner_onnx" if self._use_onnx else "gliner",
                    )
                )
        return spans


PIIRANHA_LABEL_MAP = {
    "GIVENNAME": "PERSON",
    "SURNAME": "PERSON",
    "CITY": "LOCATION",
    "STREET": "LOCATION",
    "BUILDINGNUM": "LOCATION",
    "ZIPCODE": "LOCATION",
    "DATEOFBIRTH": "DATE",
    "EMAIL": "EMAIL",
    "TELEPHONENUM": "PHONE",
    "IDCARDNUM": "ID",
    "SOCIALNUM": "ID",
    "ACCOUNTNUM": "IBAN",
    "USERNAME": "PERSON",
}


class PiiranhaDetector:
    """Option C: Piiranha v1 (mDeBERTa token classifier on CPU) + German regex."""

    name = "Option C: Piiranha-v1 (CPU) + German regex"

    def __init__(self, model_id: str = "iiiorg/piiranha-v1-detect-personal-information") -> None:
        from transformers import AutoModelForTokenClassification, AutoTokenizer, pipeline

        tokenizer = AutoTokenizer.from_pretrained(model_id)
        model = AutoModelForTokenClassification.from_pretrained(model_id)
        self._pipe = pipeline(
            "token-classification",
            model=model,
            tokenizer=tokenizer,
            aggregation_strategy="simple",
            device=-1,
        )

    def detect(self, text: str) -> list[Span]:
        spans = detect_german_regex(text)
        preds = self._pipe(text)
        for p in preds:
            raw_label = p["entity_group"]
            mapped = PIIRANHA_LABEL_MAP.get(raw_label)
            if not mapped:
                continue
            start, end = int(p["start"]), int(p["end"])
            spans.append(
                Span(
                    start=start,
                    end=end,
                    entity_type=mapped,
                    text=text[start:end],
                    score=float(p["score"]),
                    source="piiranha",
                )
            )
        return spans
