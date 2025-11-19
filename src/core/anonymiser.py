"""
Anonymisation Engine
--------------------

This module performs all text anonymisation according to the specification:

• Personal Names → Name#
• Organisations → Org#
• Dates → Date#
• Phone Numbers → Phone#
• Addresses → Address#
• Email Addresses → Email#
• ID numbers → ID#
• URLs → URL#
• Pronouns → DELETE everywhere

Special “Echo” rule:
    First mention → "ECHO PTY LTD (hereafter Echo)"
    Later mentions → "Echo"

The anonymiser is deterministic within a document and uses an
AnonymisationContext to maintain consistency.

This engine receives TEXT, not files — processors feed it text chunks.
"""

from __future__ import annotations
import re
from typing import List, Dict, Optional
from dataclasses import dataclass, field

from .anonymisation_context import AnonymisationContext
from .types import EntityType, DetectedEntity
from .nlp_engine import NLPEngine


# ---------------------------------------------------------------------------
# PRONOUNS
# ---------------------------------------------------------------------------

PRONOUNS = {
    "he", "him", "his",
    "she", "her", "hers",
    "they", "them", "their", "theirs",
    "it", "its",
    "we", "us", "our", "ours",
    "you", "your", "yours",
    "i", "me", "my", "mine",
}


# ---------------------------------------------------------------------------
# MAIN ENGINE
# ---------------------------------------------------------------------------

class Anonymiser:
    """
    The main anonymiser used by both DOCX and PDF processors.
    """

    def __init__(self):
        self.nlp = NLPEngine()

    # ------------------------------------------------------------------

    def anonymise_text(
        self,
        text: str,
        ctx: AnonymisationContext,
        *,
        enable_echo_rule: bool = True,
    ) -> str:
        """
        Full anonymisation pipeline on a single text block.
        """
        if not text.strip():
            return text

        # Preprocess split names across line breaks or hyphens
        text = self._merge_line_broken_words(text)

        # Run NLP engine over clean text
        entities = self.nlp.detect_entities(text)

        # Sort entities in reverse order (avoid offset shifting issues)
        entities_sorted = sorted(entities, key=lambda e: e.start, reverse=True)

        output = text

        for ent in entities_sorted:
            replacement = self._resolve_replacement(ent, ctx, enable_echo_rule)
            if replacement == "":
                # Pronoun deletion → remove token
                output = output[:ent.start] + output[ent.end:]
            else:
                output = output[:ent.start] + replacement + output[ent.end:]

        return output

    # ------------------------------------------------------------------
    # ENTITY RESOLUTION
    # ------------------------------------------------------------------

    def _resolve_replacement(
        self,
        ent: DetectedEntity,
        ctx: AnonymisationContext,
        enable_echo_rule: bool
    ) -> str:

        etype = ent.entity_type

        # PRONOUNS → delete
        if etype == "PRONOUN":
            return ""

        # Special: Echo rule (Applicant)
        if enable_echo_rule and etype == "APPLICANT":
            return self._handle_echo(ent.text, ctx)

        # Normal entity mapping
        tag = self._entity_tag_for(etype)
        if tag is None:
            return ent.text

        # Consistent mapping
        return ctx.map_entity(ent.text, tag)

    # ------------------------------------------------------------------

    def _entity_tag_for(self, etype: str) -> Optional[str]:
        """Returns base tag name for the entity."""
        mapping = {
            "PERSON": "Name",
            "ORG": "Org",
            "DATE": "Date",
            "PHONE": "Phone",
            "ADDRESS": "Address",
            "EMAIL": "Email",
            "ID": "ID",
            "URL": "URL",
        }
        return mapping.get(etype, None)

    # ------------------------------------------------------------------
    # SPECIAL ‘ECHO’ RULE
    # ------------------------------------------------------------------

    def _handle_echo(self, text: str, ctx: AnonymisationContext) -> str:
        """
        First occurrence → "ECHO PTY LTD (hereafter Echo)"
        Following → "Echo"
        """
        if ctx.echo_seen:
            return "Echo"
        else:
            ctx.echo_seen = True
            return "ECHO PTY LTD (hereafter Echo)"

    # ------------------------------------------------------------------
    # LINE-BREAK WORD MERGING
    # ------------------------------------------------------------------

    def _merge_line_broken_words(self, text: str) -> str:
        """
        Fixes words split across hyphen+linebreak or hard breaks.
        E.g.:

            "John Sm-
             ith attended"

        → "John Smith attended"

        Also catches common DOCX hyphenation artifacts.
        """

        # Case 1: hyphen + newline → no hyphen
        text = re.sub(r"(\w+)[\-‐-]\n(\w+)", r"\1\2", text)

        # Case 2: newline inside a token
        text = re.sub(r"(\w+)\n(\w+)", r"\1\2", text)

        return text


# ---------------------------------------------------------------------------
# HELPER
# ---------------------------------------------------------------------------

def anonymise_block(text: str, ctx: AnonymisationContext) -> str:
    """
    Convenience wrapper for processors.
    """
    engine = Anonymiser()
    return engine.anonymise_text(text, ctx)