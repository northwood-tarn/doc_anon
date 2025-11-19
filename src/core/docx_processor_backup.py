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
from typing import List
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.text.run import Run
from docx.table import Table, _Cell
from docx.opc.constants import RELATIONSHIP_TYPE as RT

from .anonymisation_context import AnonymisationContext
from .anonymiser import Anonymiser
from .types import ProcessResult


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

        try:
            doc = Document(file_path)

            # Process all major text-bearing parts
            self._process_paragraphs(doc.paragraphs, ctx)
            self._process_tables(doc.tables, ctx)
            self._process_headers(doc, ctx)
            self._process_footers(doc, ctx)
            self._process_footnotes(doc, ctx)
            self._process_hyperlinks(doc, ctx)

            # Replace images
            self._process_images(doc)

            # Apply minimal document-level style
            self._apply_minimal_document_style(doc)

            # Final cleanup and save
            doc.save(output_path)

            return ProcessResult(file_path, output_path, "ok", None)

        except Exception as exc:
            return ProcessResult(file_path, None, "error", f"DOCX processing failed: {exc}")

    # ----------------------------------------------------------------------
    # TEXT PROCESSING
    # ----------------------------------------------------------------------

    def _process_paragraphs(self, paragraphs, ctx):
        for para in paragraphs:
            self._clean_paragraph_formatting(para)

            # Reconstruct full paragraph text
            combined = "".join(run.text for run in para.runs)

            # Anonymise
            clean = self.anon.anonymise_text(combined, ctx)

            # ASCII normalisation
            clean = ascii_normalise(clean)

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
        Replace all existing runs with a single clean run.
        """
        # Delete all runs
        for run in para.runs:
            run.clear()

        # Insert one clean run
        if para.runs:
            para.runs[0].text = text
        else:
            run = para.add_run(text)

    # ----------------------------------------------------------------------

    def _clean_paragraph_formatting(self, para):
        """
        Remove page breaks, background shading, and force black text.
        """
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
            # If anything goes wrong, we just skip page-break cleanup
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
            pass  # Formatting cleanup is best-effort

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
                    new_text = url_pattern.sub(lambda m: ctx.map_entity(m.group(0), "URL"), run.text)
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
            normal_style = styles['Normal']
            font = normal_style.font
            font.color.rgb = None  # Reset any existing color
            from docx.shared import RGBColor
            font.color.rgb = RGBColor(0, 0, 0)
        except Exception:
            pass  # Best effort, do not fail processing


def process_docx_file(input_path, output_dir):
    """
    Thin wrapper so BatchRunner can call a simple functional API.
    Accepts input_path as Path or str.
    """
    if not isinstance(input_path, Path):
        input_path = Path(input_path)
    output_dir = Path(output_dir)
    processor = DOCXProcessor()   # or your class name
    output_path = output_dir / (input_path.stem + "_anon.docx")
    
    result = processor.process(str(input_path), str(output_path))
    return result

# ---------------------------------------------------------------------------
# END
# ---------------------------------------------------------------------------