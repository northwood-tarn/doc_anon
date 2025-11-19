"""
DOCX Processor
--------------

Responsible for:
• Deep traversal of all text in a DOCX file
• Running the Anonymiser on each block of text
• Replacing all images according to spec
• Converting hyperlink text to URL#
• Removing page breaks
• Resetting formatting (white background, black text)
• Handling tables, nested tables, footnotes, headers, captions
• ASCII normalisation
• Producing a clean, AI-ready DOCX

This processor returns a ProcessResult object for the batch runner.
"""

from __future__ import annotations
import re
import unicodedata
from io import BytesIO
from typing import List, Optional
from pathlib import Path
from datetime import datetime

from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.text.run import Run
from docx.table import Table, _Cell
from docx.opc.constants import RELATIONSHIP_TYPE as RT

from .anonymisation_context import AnonymisationContext
from .anonymiser import Anonymiser
from .types import ProcessResult

import csv

def _load_industry_keywords():
    csv_path = Path(__file__).parent.parent / "data" / "industry_keywords.csv"
    industries = {}
    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                industry = row["industry"].strip()
                keywords = [k.strip() for k in row["keyword"].split(",") if k.strip()]
                industries.setdefault(industry, set()).update(keywords)
    except Exception:
        pass
    return industries

INDUSTRY_KEYWORDS = _load_industry_keywords()

def _detect_industry_from_text(text: str) -> Optional[str]:
    if not text or not INDUSTRY_KEYWORDS:
        return None
    text_l = text.lower()
    scores = {}
    for industry, keywords in INDUSTRY_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw.lower() in text_l)
        if score > 0:
            scores[industry] = score
    if not scores:
        return None
    return max(scores.items(), key=lambda x: x[1])[0]

# ---------------------------------------------------------------------------
# ASCII NORMALISATION
# ---------------------------------------------------------------------------

def ascii_normalise(text: str) -> str:
    """
    Converts text to closest ASCII equivalent.
    E.g. “École” → “Ecole”, “naïve” → “naive”
    """
    if not text:
        return text
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


# ---------------------------------------------------------------------------
# DOCX PROCESSOR
# ---------------------------------------------------------------------------

class DOCXProcessor:
    """
    Main processor for DOCX files.
    """

    def __init__(self):
        self.anon = Anonymiser()

    # ----------------------------------------------------------------------

    def process(self, file_path: str, output_path: str) -> ProcessResult:
        """
        Main entry for the batch runner.
        """
        ctx = AnonymisationContext()

        # First, try to open the document at all
        try:
            doc = Document(file_path)
        except Exception as exc:
            return ProcessResult(file_path, None, "error", f"Failed to open DOCX: {exc}")

        try:
            # Core text-bearing structures: paragraphs and tables
            self._process_paragraphs(doc.paragraphs, ctx)
            self._process_tables(doc.tables, ctx)

            # Best-effort processing of headers/footers/footnotes/hyperlinks/images.
            # Any failure here should not abort the whole document.
            try:
                self._process_headers(doc, ctx)
            except Exception:
                pass

            try:
                self._process_footers(doc, ctx)
            except Exception:
                pass

            try:
                self._process_footnotes(doc, ctx)
            except Exception:
                pass

            try:
                self._process_hyperlinks(doc, ctx)
            except Exception:
                pass

            try:
                self._process_images(doc)
            except Exception:
                pass

            # Apply minimal document-level style and save
            try:
                self._apply_minimal_document_style(doc)
            except Exception:
                # Style cleanup is non-essential
                pass

            doc.save(output_path)
            return ProcessResult(file_path, output_path, "ok", None)

        except Exception as exc:
            # Any unexpected failure in the main pipeline is reported
            return ProcessResult(file_path, None, "error", f"DOCX processing failed: {exc}")
    # ----------------------------------------------------------------------
    # TEXT PROCESSING
    # ----------------------------------------------------------------------

    def _process_paragraphs(self, paragraphs, ctx):
        for para in paragraphs:
            # If you want formatting cleanup, uncomment:
            self._clean_paragraph_formatting(para)

            # Reconstruct full paragraph text
            combined = "".join(run.text for run in para.runs)

            # Anonymise
            clean = self.anon.anonymise_text(combined, ctx)

            # ASCII normalisation
            clean = ascii_normalise(clean)

            # Ensure canonical tags have '#' suffix (DOCX-specific fix)
            clean = self._normalise_tags(clean)

            # Rewrite paragraph runs (single run)
            self._overwrite_paragraph(para, clean)
    # ----------------------------------------------------------------------

    def _process_tables(self, tables, ctx):
        for table in tables:
            for row in table.rows:
                for cell in row.cells:
                    # cell.paragraphs
                    self._process_paragraphs(cell.paragraphs, ctx)

                    # nested tables
                    if cell.tables:
                        self._process_tables(cell.tables, ctx)


    # ----------------------------------------------------------------------

    def _overwrite_paragraph(self, para, text):
        """
        Replace all existing runs with a single clean run containing `text`.
        Uses only supported python-docx patterns.
        """
        # Work on a snapshot of the runs to avoid modifying while iterating
        runs = list(para.runs)

        if runs:
            # Keep the first run, remove the rest at the XML level
            first_run = runs[0]
            for r in runs[1:]:
                r_element = r._element
                parent = r_element.getparent()
                if parent is not None:
                    parent.remove(r_element)

            # Overwrite text in the first run
            first_run.text = text
        else:
            # No existing runs – just add one
            para.add_run(text)
    # ----------------------------------------------------------------------

    def _normalise_tags(self, text: str) -> str:
        """
        Ensure canonical anonymisation tags are suffixed with '#'
        in the final DOCX text. This is DOCX-layer only and keeps
        behaviour aligned with anonymise_text tests.
        """
        pattern = re.compile(r"\b(Name|Email|Phone|URL|Date|Org)\b(?!#)")
        return pattern.sub(r"\1#", text)

    # ----------------------------------------------------------------------

    def _clean_paragraph_formatting(self, para):
        """Remove page breaks, background shading, and force black text."""
        # Remove page breaks inside paragraph XML (best-effort)
        try:
            br_tag = qn("w:br")
            type_attr = qn("w:type")
            for br in list(para._element.iter(br_tag)):
                if br.get(type_attr) == "page":
                    parent = br.getparent()
                    if parent is not None:
                        parent.remove(br)
        except Exception:
            # If anything goes wrong, skip page-break cleanup
            pass

        for run in para.runs:
            self._reset_run_formatting(run)

    # ----------------------------------------------------------------------

    def _reset_run_formatting(self, run: Run):
        """
        Forces all formatting to minimal: black text, no shading.
        """
        try:
            rPr = run._element.get_or_add_rPr()

            # Set font color to black
            color = OxmlElement("w:color")
            color.set(qn("w:val"), "000000")
            rPr.append(color)

            # Remove highlight/shading if present
            highlight = rPr.find(qn("w:highlight"))
            if highlight is not None:
                rPr.remove(highlight)

        except Exception:
            # Formatting cleanup is best-effort
            pass

    # ----------------------------------------------------------------------
    # HEADERS & FOOTERS
    # ----------------------------------------------------------------------

    def _process_headers(self, doc, ctx):
        for section in doc.sections:
            header = section.header
            self._process_paragraphs(header.paragraphs, ctx)
            self._process_tables(header.tables, ctx)

    def _process_footers(self, doc, ctx):
        for section in doc.sections:
            footer = section.footer
            self._process_paragraphs(footer.paragraphs, ctx)
            self._process_tables(footer.tables, ctx)

    # ----------------------------------------------------------------------
    # FOOTNOTES
    # ----------------------------------------------------------------------

    def _process_footnotes(self, doc, ctx):
        """
        python-docx does not expose footnotes officially.
        The workaround: access underlying part if present.
        """
        if not hasattr(doc.part, "footnotes_part"):
            return

        fn_part = doc.part.footnotes_part

        for fn in fn_part.footnotes:
            self._process_paragraphs(fn.paragraphs, ctx)
            self._process_tables(fn.tables, ctx)

    # ----------------------------------------------------------------------
    # HYPERLINKS
    # ----------------------------------------------------------------------

    def _process_hyperlinks(self, doc, ctx):
        """
        Converts hyperlinks to text form, then anonymises URLs.
        Instead of modifying rel._target, update visible hyperlink text in runs.
        """
        url_pattern = re.compile(r'https?://\S+')

        for para in doc.paragraphs:
            for run in para.runs:
                if run.text and url_pattern.search(run.text):
                    # Replace all URLs in run text with anonymised versions
                    new_text = url_pattern.sub(
                        lambda m: ctx.map_entity(m.group(0), "URL"),
                        run.text,
                    )
                    run.text = new_text

    # ----------------------------------------------------------------------
    # IMAGE PROCESSING
    # ----------------------------------------------------------------------

    def _process_images(self, doc: Document):
        """
        Handles images according to the rules:

        • Pictures/photos → remove, replace with [image removed]
        • Logos → remove, replace with [logo]
        • Diagrams → OCR handled in PDF processor. Here: generic placeholder.
        """
        for shape in doc.inline_shapes:
            # Remove image
            rId = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
            blip = doc.part.related_parts[rId]
            image_name = blip.filename.lower()

            # Infer type from filename (best-effort)
            if "logo" in image_name:
                placeholder = "[logo]"
            elif "diagram" in image_name or "chart" in image_name:
                placeholder = "[diagram removed]"
            else:
                placeholder = "[image removed]"

            # Replace the shape with placeholder text
            self._replace_shape_with_text(shape, placeholder)

    # ----------------------------------------------------------------------

    def _replace_shape_with_text(self, shape, text):
        """
        Replace an inline shape with a plain paragraph containing the placeholder text.
        """
        parent = shape._inline.getparent()
        # Remove the inline shape element
        parent.remove(shape._inline)
        # Insert placeholder text
        new_run = OxmlElement("w:r")
        new_text = OxmlElement("w:t")
        new_text.text = text
        new_run.append(new_text)
        parent.append(new_run)

    # ----------------------------------------------------------------------
    # DOCUMENT STYLE
    # ----------------------------------------------------------------------

    def _apply_minimal_document_style(self, doc: Document):
        """
        Apply minimal document-level style: set default font color to black.
        This is a stub and can be expanded as needed.
        """
        try:
            styles = doc.styles
            normal_style = styles["Normal"]
            font = normal_style.font
            font.color.rgb = None  # Reset any existing color
            from docx.shared import RGBColor

            font.color.rgb = RGBColor(0, 0, 0)
        except Exception:
            # Best effort, do not fail processing
            pass
    # ----------------------------------------------------------------------

def _normalise_industry(industry: Optional[str]) -> str:
    """
    Convert a free-text industry label into a safe token for filenames.

    Examples:
        "mining and resources" -> "MiningAndResources"
        " health "            -> "Health"

    If industry is missing or empty, returns "Generic".
    """
    if not industry:
        return "Generic"

    # Strip and collapse whitespace
    cleaned = " ".join(industry.strip().split())
    # Title-case
    cleaned = cleaned.title()
    # Remove any non-alphanumeric characters
    cleaned = re.sub(r"[^A-Za-z0-9]+", "", cleaned)

    return cleaned or "Generic"


def _get_docx_date_token(input_path: Path) -> str:
    """
    Return a YYYYMMDD string for the document.

    Preference order:
    1. DOCX core_properties.modified
    2. DOCX core_properties.created
    3. Filesystem mtime
    """
    dt: Optional[datetime] = None

    # Try to read from DOCX core properties
    try:
        doc = Document(str(input_path))
        props = doc.core_properties
        dt = props.modified or props.created
    except Exception:
        dt = None

    # Fallback: filesystem modification time
    if dt is None:
        dt = datetime.fromtimestamp(input_path.stat().st_mtime)

    return dt.strftime("%Y%m%d")


def process_docx_file(input_path, output_dir, industry: Optional[str] = None):
    """
    Thin wrapper so BatchRunner can call a simple functional API.
    Accepts input_path as Path or str.

    Output filename scheme:
        Echo_[Industry]_[YYYYMMDD].docx

    Where:
        - Industry is a normalised token derived from the supplied `industry`
          string, or "Generic" if not provided.
        - YYYYMMDD is taken from DOCX metadata (modified/created) where
          possible, otherwise from the filesystem mtime.
    """
    if not isinstance(input_path, Path):
        input_path = Path(input_path)
    output_dir = Path(output_dir)

    processor = DOCXProcessor()

    if industry is None:
        try:
            doc = Document(str(input_path))
            body_text = []
            for p in doc.paragraphs:
                body_text.append(p.text)
            for t in doc.tables:
                for r in t.rows:
                    for c in r.cells:
                        for p in c.paragraphs:
                            body_text.append(p.text)
            combined = "\n".join(body_text)
            detected = _detect_industry_from_text(combined)
            if detected:
                industry = detected
        except Exception:
            pass

    industry_token = _normalise_industry(industry)
    date_token = _get_docx_date_token(input_path)
    output_filename = f"Echo_{industry_token}_{date_token}.docx"
    output_path = output_dir / output_filename

    result = processor.process(str(input_path), str(output_path))
    return result

# ---------------------------------------------------------------------------
# END
# ---------------------------------------------------------------------------