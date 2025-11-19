from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional


Status = Literal["ok", "skipped", "error"]

# Entity types recognised by the NLP engine / anonymiser.
EntityType = Literal[
    "PERSON",    # personal names
    "ORG",       # organisations
    "DATE",      # dates
    "PHONE",     # phone numbers
    "ADDRESS",   # postal / street addresses
    "EMAIL",     # email addresses
    "ID",        # document / ID numbers
    "URL",       # URLs and hyperlinks
    "PRONOUN",   # pronouns to be deleted
    "APPLICANT", # special-case: Echo / applicant entity
]


@dataclass
class DetectedEntity:
    """Span of detected sensitive text in a string.

    `start`/`end` are character offsets into the original text.
    `text` is the raw substring.
    `entity_type` describes what kind of thing was found.
    """

    start: int
    end: int
    text: str
    entity_type: EntityType


@dataclass
class ProcessResult:
    input_path: Path
    output_path: Optional[Path]
    status: Status
    error: Optional[str] = None

    # Backwards-compatible aliases for tests / callers that expect *file* names

    @property
    def input_file(self) -> str:
        return self.input_path

    @property
    def output_file(self) -> Optional[str]:
        return self.output_path