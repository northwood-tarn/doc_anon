from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List
import spacy

from .anonymisation_context import AnonymisationContext
from .types import DetectedEntity, EntityType  # type: ignore[import]

from .anonymisation_context import AnonymisationContext
from .types import DetectedEntity, EntityType  # type: ignore[import]
from .curated_entities import load_curated_entities, CuratedEntity

# ---------- basic patterns ----------

EMAIL_RE = re.compile(
    r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"
)

URL_RE = re.compile(
    r"\bhttps?://[^\s]+|\bwww\.[^\s]+\b"
)

PHONE_RE = re.compile(
    r"""
    (?:
        \+?\d{1,3}[\s-]?)?                # optional country code
        (?:\(?\d{2,4}\)?[\s-]?)?          # optional area code
        \d{3}[\s-]?\d{3,4}                # main number
    """,
    re.VERBOSE,
)

DATE_RE = re.compile(
    r"""
    \b(
        \d{1,2} [/-] \d{1,2} [/-] \d{2,4}        # 01/02/2024
        |
        \d{1,2}\s+
        (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|
           January|February|March|April|June|July|August|
           September|October|November|December)
        \s+\d{2,4}                               # 12 March 2024
    )\b
    """,
    re.VERBOSE | re.IGNORECASE,
)

ADDRESS_RE = re.compile(
    r"""
    \b
    \d{1,5}                     # street number
    \s+
    [A-Z0-9][A-Za-z\-. ]{1,40}?      # street name (no digits after first char)
    \s+
    (?:St|Street|Rd|Road|Ave|Avenue|Blvd|Boulevard|
       Pl|Place|Dr|Drive|Ct|Court|Lane|Ln)\b
    """,
    re.VERBOSE | re.IGNORECASE,
)

PRONOUNS: Iterable[str] = (
    "i", "me", "my", "mine", "myself",
    "we", "us", "our", "ours", "ourselves",
    "you", "your", "yours", "yourself", "yourselves",
    "he", "him", "his", "himself",
    "she", "her", "hers", "herself",
    "they", "them", "their", "theirs", "themselves",
    "it", "its", "itself",
)

PRONOUN_RE = re.compile(
    r"\b(" + "|".join(re.escape(p) for p in PRONOUNS) + r")\b",
    re.IGNORECASE,
)

ECHO_RE = re.compile(
    r"\b(echo(?:\s+pty\s+ltd)?)\b",
    re.IGNORECASE,
)


# Prefer the largest available model: en_core_web_trf (~500MB).
# Fallback: small model en_core_web_sm.
NLP = None

# Try transformer model first
try:
    import en_core_web_trf  # type: ignore[import]
    NLP = en_core_web_trf.load()
except Exception:
    try:
        NLP = spacy.load("en_core_web_trf")
    except Exception:
        NLP = None

# If still None, fallback to small model
if NLP is None:
    try:
        import en_core_web_sm  # type: ignore[import]
        NLP = en_core_web_sm.load()
    except Exception:
        try:
            NLP = spacy.load("en_core_web_sm")
        except Exception:
            NLP = None


def _apply_ner(text: str) -> str:
    """Apply spaCy NER to mask PERSON/ORG/LOCATION/DATE entities.

    This runs before pronoun stripping and regex-based anonymisation, and
    is conservative: it skips anything already anonymised or containing
    the Echo marker.
    """
    if NLP is None or not text or not text.strip():
        return text

    doc = NLP(text)
    spans = []  # (start, end, replacement)

    for ent in doc.ents:
        label = ent.label_
        raw = ent.text
        lower_raw = raw.lower()

        # Do not touch Echo special case markers or already anonymised tags
        if "echo" in lower_raw or "#" in raw:
            continue

        repl = None
        if label == "PERSON":
            repl = "Name#"
        elif label == "ORG":
            repl = "Org#"
        elif label in ("GPE", "LOC"):
            repl = "Address#"
        elif label == "DATE":
            repl = "Date#"

        if repl is None:
            continue

        spans.append((ent.start_char, ent.end_char, repl))

    if not spans:
        return text

    spans.sort(key=lambda s: s[0])

    parts = []
    last = 0
    for start, end, repl in spans:
        if start < last:
            # overlapping span, skip
            continue
        parts.append(text[last:start])
        parts.append(repl)
        last = end

    parts.append(text[last:])
    return "".join(parts)


def _apply_echo_rule(text: str, ctx: AnonymisationContext) -> str:
    def replacer(match: re.Match[str]) -> str:
        if not ctx.applicant_seen:
            ctx.applicant_seen = True
            return "ECHO PTY LTD (hereafter Echo)"
        return "Echo"
    return ECHO_RE.sub(replacer, text)


def _strip_pronouns(text: str) -> str:
    without = PRONOUN_RE.sub("", text)
    return re.sub(r"\s+", " ", without).strip()


def anonymise_text(text: str, ctx: AnonymisationContext) -> str:
    """
    High-level anonymisation helper used by legacy code.

    This is now implemented in terms of the NLPEngine detection API so that
    both the "reporting" path (detect_entities) and the "rewrite" path use
    the same underlying logic:

    - Normalise line-broken / hyphen-split words
    - Detect entities (Echo, regex-based, pronouns, NER)
    - Rewrite:
      * EMAIL      -> Email#
      * URL        -> URL#
      * ID         -> ID#
      * PHONE      -> Phone#
      * DATE       -> Date#
      * ADDRESS    -> Address#
      * PERSON     -> Name#
      * ORG        -> Org#
      * APPLICANT  -> Echo rule:
                       first occurrence -> "ECHO PTY LTD (hereafter Echo)"
                       subsequent       -> "Echo"
      * PRONOUN    -> deleted
    """
    if not text:
        return text

    # Work on a normalised version; we don't try to preserve original
    # line breaks exactly, since the output is AI-ready text rather than
    # a faithful visual layout.
    norm = _merge_line_broken_words(text)

    engine = NLPEngine()
    entities = engine.detect_entities(norm)

    if not entities:
        # No detected entities; return a whitespace-normalised version
        # to avoid weird gaps from prior processing steps.
        return re.sub(r"\s+", " ", norm).strip()

    pieces: list[str] = []
    cursor = 0

    for ent in entities:
        # Copy any plain text between the last entity and this one
        if ent.start > cursor:
            pieces.append(norm[cursor:ent.start])

        replacement: str

        if ent.entity_type == "PRONOUN":
            # Drop pronouns entirely
            replacement = ""
        elif ent.entity_type == "APPLICANT":
            # Echo rule with per-document context
            if not ctx.applicant_seen:
                ctx.applicant_seen = True
                replacement = "ECHO PTY LTD (hereafter Echo)"
            else:
                replacement = "Echo"
        elif ent.entity_type == "EMAIL":
            replacement = "Email#"
        elif ent.entity_type == "URL":
            replacement = "URL#"
        elif ent.entity_type == "PHONE":
            replacement = "Phone#"
        elif ent.entity_type == "DATE":
            replacement = "Date#"
        elif ent.entity_type == "ADDRESS":
            replacement = "Address#"
        elif ent.entity_type == "PERSON":
            replacement = "Name#"
        elif ent.entity_type == "ORG":
            replacement = "Org#"
        else:
            # Unknown entity type; leave text as-is
            replacement = ent.text

        pieces.append(replacement)
        cursor = ent.end

    # Append any trailing text after the last entity
    if cursor < len(norm):
        pieces.append(norm[cursor:])

    out = "".join(pieces)
    # Normalise whitespace to keep things tidy after deletions
    out = re.sub(r"\s+", " ", out)
    return out.strip()


def _merge_line_broken_words(text: str) -> str:
    """Merge words split across hyphens and line breaks.

    Examples:
        "John Sm-\nith" -> "John Smith"
        "John\nSmith"   -> "JohnSmith" (for NER purposes)
    """
    # Case 1: hyphen + newline between word parts
    text = re.sub(r"(\w+)[\-‐-]\n(\w+)", r"\1\2", text)

    # Case 2: bare newline between word parts
    text = re.sub(r"(\w+)\n(\w+)", r"\1\2", text)

    return text


# ------------------------------------------------------------------
# New-style NLP engine: entity detection API (non-mutating)
# ------------------------------------------------------------------

class NLPEngine:
    """
    New-style NLP facade: detect entities without mutating text.
    Existing code may still call `anonymise_text`; that is now considered
    a legacy helper. The anonymiser engine should call `detect_entities`.
    """

    def __init__(self) -> None:
        # spaCy model may be None if not available; regex detectors still work.
        self._nlp = NLP
        # Curated Aurora-specific entities (offline, high-precision).
        self._curated: list[CuratedEntity] = load_curated_entities()
        self._curated_lower: list[tuple[str, CuratedEntity]] = [
            (ce.phrase.lower(), ce) for ce in self._curated
        ]

    def detect_entities(self, text: str) -> List[DetectedEntity]:
        """
        Detect entities in raw text and return a list of DetectedEntity
        instances. This does not rewrite the text; it only reports spans.
        """
        if not text or not text.strip():
            return []

        # Normalise line-broken / hyphen-split words before detection
        text_norm = _merge_line_broken_words(text)

        entities: List[DetectedEntity] = []

        # Order here is roughly: Curated, Echo, regex, pronouns, NER.
        entities.extend(self._detect_curated_entities(text_norm))
        entities.extend(self._detect_echo(text_norm))
        entities.extend(self._detect_regex_entities(text_norm))
        entities.extend(self._detect_pronouns(text_norm))
        entities.extend(self._detect_ner_entities(text_norm))

        return self._merge_entities(entities)

    # ------------------------------------------------------------------
    # Individual detectors
    # ------------------------------------------------------------------

    def _detect_curated_entities(self, text: str) -> List[DetectedEntity]:
        """
        High-priority Aurora-specific entities, matched by simple
        case-insensitive substring. This runs before regex and NER.
        """
        if not text:
            return []

        lowered = text.lower()
        results: List[DetectedEntity] = []

        for phrase_lower, ce in self._curated_lower:
            start = 0
            while True:
                idx = lowered.find(phrase_lower, start)
                if idx == -1:
                    break
                end = idx + len(phrase_lower)
                span_text = text[idx:end]
                results.append(
                    DetectedEntity(
                        start=idx,
                        end=end,
                        text=span_text,
                        entity_type=ce.entity_type,
                    )
                )
                start = end

        return results

    def _detect_pronouns(self, text: str) -> List[DetectedEntity]:
        results: List[DetectedEntity] = []
        for m in PRONOUN_RE.finditer(text):
            results.append(
                DetectedEntity(
                    start=m.start(),
                    end=m.end(),
                    text=m.group(),
                    entity_type="PRONOUN",
                )
            )
        return results

    def _detect_echo(self, text: str) -> List[DetectedEntity]:
        results: List[DetectedEntity] = []
        for m in ECHO_RE.finditer(text):
            results.append(
                DetectedEntity(
                    start=m.start(),
                    end=m.end(),
                    text=m.group(),
                    entity_type="APPLICANT",
                )
            )
        return results

    def _detect_regex_entities(self, text: str) -> List[DetectedEntity]:
        results: List[DetectedEntity] = []

        for m in EMAIL_RE.finditer(text):
            results.append(
                DetectedEntity(
                    start=m.start(),
                    end=m.end(),
                    text=m.group(),
                    entity_type="EMAIL",
                )
            )

        for m in URL_RE.finditer(text):
            results.append(
                DetectedEntity(
                    start=m.start(),
                    end=m.end(),
                    text=m.group(),
                    entity_type="URL",
                )
            )

        for m in PHONE_RE.finditer(text):
            results.append(
                DetectedEntity(
                    start=m.start(),
                    end=m.end(),
                    text=m.group(),
                    entity_type="PHONE",
                )
            )

        for m in DATE_RE.finditer(text):
            results.append(
                DetectedEntity(
                    start=m.start(),
                    end=m.end(),
                    text=m.group(),
                    entity_type="DATE",
                )
            )

        for m in ADDRESS_RE.finditer(text):
            results.append(
                DetectedEntity(
                    start=m.start(),
                    end=m.end(),
                    text=m.group(),
                    entity_type="ADDRESS",
                )
            )

        return results

    def _detect_ner_entities(self, text: str) -> List[DetectedEntity]:
        """
        Mirror the behaviour of `_apply_ner`, but return spans instead of
        mutating the string. If the spaCy model is unavailable, this is a no-op.
        """
        if self._nlp is None or not text or not text.strip():
            return []

        doc = self._nlp(text)
        results: List[DetectedEntity] = []

        for ent in doc.ents:
            label = ent.label_
            raw = ent.text
            lower_raw = raw.lower()

            # Do not touch Echo or already anonymised tags
            if "echo" in lower_raw or "#" in raw:
                continue

            etype: EntityType | None = None
            if label == "PERSON":
                etype = "PERSON"
            elif label == "ORG":
                etype = "ORG"
            # IMPORTANT: do NOT treat all GPE/LOC as ADDRESS.
            # Street addresses are handled by ADDRESS_RE; this avoids
            # personal names being mis-labelled as Address.
            elif label == "DATE":
                etype = "DATE"

            if etype is None:
                continue

            results.append(
                DetectedEntity(
                    start=ent.start_char,
                    end=ent.end_char,
                    text=raw,
                    entity_type=etype,
                )
            )

        return results

    # ------------------------------------------------------------------
    # Merge / overlap resolution
    # ------------------------------------------------------------------

    def _merge_entities(self, entities: List[DetectedEntity]) -> List[DetectedEntity]:
        """Overlap resolution with type-aware priority.

        We prefer explicit regex / special-case entities over spaCy NER guesses.
        Priority (lower is stronger):

        0: APPLICANT, EMAIL, URL, PHONE, DATE, ADDRESS
        1: PERSON, ORG
        2: PRONOUN (we can always drop pronouns if nothing else claims span)

        When spans overlap, the higher-priority entity wins. For equal
        priority we prefer the *shorter* span, then earlier start index.
        """
        if not entities:
            return []

        priority_map: dict[str, int] = {
            "APPLICANT": 0,
            "EMAIL": 0,
            "URL": 0,
            "PHONE": 0,
            "DATE": 0,
            "ADDRESS": 0,
            "PERSON": 1,
            "ORG": 1,
            "PRONOUN": 2,
        }

        def prio(e: DetectedEntity) -> int:
            return priority_map.get(e.entity_type, 1)

        entities_sorted = sorted(
            entities,
            key=lambda e: (
                prio(e),
                (e.end - e.start),  # shorter spans first within same priority
                e.start,
            ),
        )

        merged: List[DetectedEntity] = []
        occupied: List[tuple[int, int]] = []

        for ent in entities_sorted:
            # Check for overlap with any already-accepted span
            overlaps = any(not (ent.end <= s or ent.start >= e) for s, e in occupied)
            if overlaps:
                continue
            merged.append(ent)
            occupied.append((ent.start, ent.end))

        # Keep merged in text order for downstream consumers
        merged.sort(key=lambda e: e.start)
        return merged