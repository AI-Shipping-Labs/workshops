"""Stateful, session-scoped PII pseudonymization proxy with multi-turn consistency & swap-back."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator

from src.german_rules import Span

ENTITY_TO_TAG = {
    "PERSON": "PERSON",
    "LOCATION": "ORT",
    "ORG": "ORG",
    "DATE": "DATUM",
    "EMAIL": "EMAIL",
    "PHONE": "TELEFON",
    "IBAN": "IBAN",
    "ID": "ID",
    "PROFESSION": "BERUF",
    "NATIONALITY": "HERKUNFT",
}

PLACEHOLDER_RE = re.compile(r"\[([A-Z]+_\d+)\]")
HONORIFIC_RE = re.compile(r"^(?:(?:herr|frau|dr\.?|prof\.?)\s+)+", re.IGNORECASE)
DEMONYM_SUFFIX_RE = re.compile(r"(isch)(?:e|en|er|es|em)$", re.IGNORECASE)


def merge_spans(spans: list[Span]) -> list[Span]:
    """Resolve overlapping spans, keeping higher-priority / longer spans."""
    if not spans:
        return []
    ordered = sorted(spans, key=lambda s: (s.start, -(s.end - s.start), -s.score))
    merged: list[Span] = []
    for span in ordered:
        if not merged:
            merged.append(span)
            continue
        prev = merged[-1]
        if span.start < prev.end:
            if span.source == "regex" and prev.source != "regex" and span.score > prev.score:
                merged[-1] = span
            elif (span.end - span.start) > (prev.end - prev.start) and span.score >= prev.score:
                merged[-1] = span
        else:
            merged.append(span)
    return merged


def _canonical_key(tag: str, text: str) -> str:
    """Normalize entity text for consistent cross-turn matching."""
    cleaned = " ".join(text.strip().split()).lower()
    if tag == "PERSON":
        cleaned = HONORIFIC_RE.sub("", cleaned).strip()
        cleaned = cleaned.rstrip("'")
    elif tag == "HERKUNFT":
        cleaned = DEMONYM_SUFFIX_RE.sub(r"\1", cleaned)
    elif tag in ("TELEFON", "IBAN"):
        cleaned = re.sub(r"[\s./-]+", "", cleaned)
    return cleaned


class SessionPIIProxy:
    """Reversible in-memory session vault for multi-turn OpenAI redaction + swap-back."""

    def __init__(self, detector: Callable[[str], list[Span]]) -> None:
        self._detector = detector
        self._counters: dict[str, int] = {}
        self._key_to_placeholder: dict[tuple[str, str], str] = {}
        # Alias index for partial person mentions: (tag, token) -> set[placeholder]
        self._alias_to_placeholders: dict[tuple[str, str], set[str]] = {}
        self._placeholder_to_original: dict[str, str] = {}
        # Surface forms seen in earlier turns for vault-assisted recall boost
        self._known_surfaces: dict[str, tuple[str, str]] = {}  # lower_surface -> (entity_type, placeholder)

    def _register_aliases(self, tag: str, canonical: str, placeholder: str) -> None:
        if tag == "PERSON":
            for part in re.split(r"[\s-]+", canonical):
                if len(part) >= 3:
                    self._alias_to_placeholders.setdefault((tag, part), set()).add(placeholder)

    def _resolve_placeholder(self, entity_type: str, original: str) -> tuple[str, str]:
        """Return (placeholder, preserved_suffix) for an entity mention."""
        tag = ENTITY_TO_TAG.get(entity_type, entity_type)
        raw = original.strip()
        suffix = ""

        # Check exact or genitive match for PERSON ("Annas" -> "[PERSON_1]" + "s", "Lukas'" -> "[PERSON_1]" + "'")
        if tag == "PERSON":
            if raw.endswith("'"):
                base_cand = raw[:-1]
                base_key = _canonical_key(tag, base_cand)
                if (tag, base_key) in self._key_to_placeholder:
                    return self._key_to_placeholder[(tag, base_key)], "'"
            elif raw.endswith("s") and len(raw) >= 4:
                base_cand = raw[:-1]
                base_key = _canonical_key(tag, base_cand)
                if (tag, base_key) in self._key_to_placeholder:
                    return self._key_to_placeholder[(tag, base_key)], "s"

        canonical = _canonical_key(tag, raw)
        key = (tag, canonical)
        if key in self._key_to_placeholder:
            return self._key_to_placeholder[key], suffix

        # Alias linking for PERSON: e.g. "Dr. Martina Weber" -> "Weber" or "Martina"
        if tag == "PERSON":
            parts = [p for p in re.split(r"[\s-]+", canonical) if len(p) >= 3]
            matched_placeholders: set[str] = set()
            for part in parts:
                matched_placeholders |= self._alias_to_placeholders.get((tag, part), set())
                # Also check genitive on single token ("Webers")
                if part.endswith("s") and len(part) >= 4:
                    if (tag, part[:-1]) in self._alias_to_placeholders:
                        matched_placeholders |= self._alias_to_placeholders[(tag, part[:-1])]
                        suffix = "s"
            if len(matched_placeholders) == 1:
                existing = next(iter(matched_placeholders))
                self._key_to_placeholder[key] = existing
                self._known_surfaces[raw.lower()] = (entity_type, existing)
                return existing, suffix

        # New entity
        idx = self._counters.get(tag, 0) + 1
        self._counters[tag] = idx
        placeholder = f"[{tag}_{idx}]"
        self._key_to_placeholder[key] = placeholder
        self._placeholder_to_original[placeholder] = raw
        self._register_aliases(tag, canonical, placeholder)
        self._known_surfaces[raw.lower()] = (entity_type, placeholder)
        if canonical and canonical != raw.lower():
            self._known_surfaces[canonical] = (entity_type, placeholder)
        return placeholder, suffix

    def _vault_recall_spans(self, text: str) -> list[Span]:
        """Re-detect entities already registered in this session (handles short/noisy STT turns)."""
        spans: list[Span] = []
        if not self._known_surfaces:
            return spans
        # Longest surface first to avoid partial shadowing
        for surface in sorted(self._known_surfaces, key=len, reverse=True):
            if len(surface) < 3:
                continue
            entity_type, _ = self._known_surfaces[surface]
            pattern = re.compile(rf"(?<!\w){re.escape(surface)}(?:'|s)?(?!\w)", re.IGNORECASE)
            for m in pattern.finditer(text):
                spans.append(
                    Span(
                        start=m.start(),
                        end=m.end(),
                        entity_type=entity_type,
                        text=m.group(0),
                        score=0.98,
                        source="session_vault",
                    )
                )
        return spans

    def redact(self, text: str) -> tuple[str, list[Span]]:
        """Replace PII spans with consistent session-scoped placeholders."""
        detected = self._detector(text)
        detected.extend(self._vault_recall_spans(text))
        spans = merge_spans(detected)
        if not spans:
            return text, []

        out: list[str] = []
        cursor = 0
        for span in spans:
            out.append(text[cursor : span.start])
            placeholder, suffix = self._resolve_placeholder(span.entity_type, span.text)
            out.append(placeholder + suffix)
            cursor = span.end
        out.append(text[cursor:])
        return "".join(out), spans

    def _fix_german_genitive(self, text: str) -> str:
        for original in self._placeholder_to_original.values():
            if original and original[-1].lower() in ("s", "ß", "x", "z"):
                text = re.sub(rf"{re.escape(original)}s\b", f"{original}'", text)
        return text

    def restore(self, text: str) -> str:
        """Swap placeholders back to original values, handling German genitive cleanly."""

        def _replace(match: re.Match[str]) -> str:
            token = match.group(0)
            original = self._placeholder_to_original.get(token)
            return original if original is not None else token

        restored = PLACEHOLDER_RE.sub(_replace, text)
        return self._fix_german_genitive(restored)

    def restore_stream(self, chunks: Iterable[str]) -> Iterator[str]:
        """Low-latency streaming re-hydrator with German genitive handling."""
        buffer = ""
        pending_s_check = False  # True right after emitting a name ending in s/ß/x/z

        for chunk in chunks:
            buffer += chunk

            if pending_s_check and buffer:
                if buffer.startswith("s") and (len(buffer) == 1 or not buffer[1].isalpha()):
                    yield "'"
                    buffer = buffer[1:]
                pending_s_check = False

            while buffer:
                open_idx = buffer.find("[")
                if open_idx == -1:
                    yield buffer
                    buffer = ""
                    break
                if open_idx > 0:
                    yield buffer[:open_idx]
                    buffer = buffer[open_idx:]
                close_idx = buffer.find("]")
                if close_idx == -1:
                    if len(buffer) > 24:
                        yield buffer
                        buffer = ""
                    break
                candidate = buffer[: close_idx + 1]
                restored = self._placeholder_to_original.get(candidate, candidate)
                buffer = buffer[close_idx + 1 :]
                yield restored

                if restored != candidate and restored and restored[-1].lower() in ("s", "ß", "x", "z"):
                    if buffer:
                        if buffer.startswith("s") and (len(buffer) == 1 or not buffer[1].isalpha()):
                            yield "'"
                            buffer = buffer[1:]
                    else:
                        pending_s_check = True

        if buffer:
            yield self.restore(buffer)

    def clear_vault(self) -> None:
        """Irreversibly destroy the mapping table (call before/after exporting eval logs)."""
        self._counters.clear()
        self._key_to_placeholder.clear()
        self._alias_to_placeholders.clear()
        self._placeholder_to_original.clear()
        self._known_surfaces.clear()
