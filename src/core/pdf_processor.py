"""
PDF Processor
-------------

Handles:
• Real-text PDF extraction (PyMuPDF)
• OCR for scanned pages (Tesseract)
• Image extraction from pages
• Image classification (logo / photo / diagram)
• Diagram OCR and sensitive-text redaction (via anonymiser)
• Placeholder replacement for photos, logos
• Conversion of all content into a clean, anonymised DOCX
• ASCII normalisation
• Minimal formatting

Output is always a DOCX file, clean and AI-ready.
"""

from __future__ import annotations

import re
import csv
from datetime import datetime

import fitz  # PyMuPDF
import pytesseract
import numpy as np

from pathlib import Path
from PIL import Image, ImageOps, ImageFilter
from docx import Document
from docx.shared import Pt

from .anonymiser import Anonymiser
from .anonymisation_context import AnonymisationContext
from .types import ProcessResult


# ======================================================================
# OCR PREPROCESSING
# ======================================================================

def preprocess_image(img: Image.Image) -> Image.Image:
    """Apply grayscale, binarization, denoise, basic cleanup."""
    # grayscale
    img = img.convert("L")

    # denoise a little
    img = img.filter(ImageFilter.MedianFilter(size=3))

    # stretch contrast & binarise
    img = ImageOps.autocontrast(img)
    img = img.point(lambda x: 0 if x < 140 else 255, "1")

    return img


# ======================================================================
# IMAGE CLASSIFICATION (simple heuristics)
# ======================================================================

def classify_image(img: Image.Image) -> str:
    """
    Rough classification based on variance.

    Returns:
        "logo"
        "diagram"
        "photo"
    """
    arr = np.array(img.convert("L"))
    variance = arr.var()

    if variance < 300:     # very low complexity = likely logo
        return "logo"
    if variance < 1500:    # medium complexity = diagram
        return "diagram"
    return "photo"


# ======================================================================
# PDF PROCESSOR
# ======================================================================

class PDFProcessor:
    """
    Convert a PDF (scanned or digital) into an anonymised DOCX file.
    """

    def __init__(self):
        self.anonymiser = Anonymiser()

    # ------------------------------------------------------------------
    def process(self, file_path: str, output_path: str) -> ProcessResult:
        ctx = AnonymisationContext()

        try:
            pdf = fitz.open(file_path)
            out_doc = Document()

            for page in pdf:
                self._process_page(page, out_doc, ctx)

            out_doc.save(output_path)

            return ProcessResult(file_path, output_path, "ok", None)

        except Exception as exc:
            return ProcessResult(file_path, None, "error", f"PDF processing failed: {exc}")

    # ------------------------------------------------------------------
    def _process_page(self, page, out_doc: Document, ctx: AnonymisationContext):
        """
        Handles text, OCR fallback, images, diagram OCR, placeholders.
        """

        # -------- TEXT LAYER ----------
        try:
            text = page.get_text("text")
        except Exception:
            text = ""

        if text.strip():
            clean = self.anonymiser.anonymise_text(text, ctx)
            clean = self._ascii(clean)
            clean = self._normalise_tags(clean)
            self._write_paragraph(out_doc, clean)

        else:
            # No text → fallback to OCR on full page snapshot
            pix = page.get_pixmap(dpi=300)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

            clean_text = self._ocr_fallback(img, ctx)
            if clean_text:
                clean_text = self._ascii(clean_text)
                clean_text = self._normalise_tags(clean_text)
                self._write_paragraph(out_doc, clean_text)

        # -------- IMAGE LAYER ----------
        images = page.get_images(full=True)
        for (xref, *_) in images:
            pix = fitz.Pixmap(page.parent, xref)

            # Convert pixmap to PIL
            if pix.n < 5:  # RGB or grayscale
                mode = "RGB" if pix.n == 3 else "L"
                pil_img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
            else:
                # has alpha or something more complex – convert to RGB
                pix = fitz.Pixmap(fitz.csRGB, pix)
                pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

            classification = classify_image(pil_img)

            if classification == "logo":
                # Logos removed, replaced with placeholder
                self._write_paragraph(out_doc, "[logo]")
            elif classification == "diagram":
                # Diagram – OCR text and anonymise
                diagram_text = self._ocr_diagram(pil_img)
                redacted = self.anonymiser.anonymise_text(diagram_text, ctx)
                self._insert_redacted_diagram(out_doc, diagram_text, redacted)
            else:
                # Generic photo / picture – remove and annotate
                self._write_paragraph(out_doc, "[image removed]")

    # ------------------------------------------------------------------
    # TEXT OUTPUT HELPERS
    # ------------------------------------------------------------------

    def _write_paragraph(self, out_doc: Document, text: str):
        """
        Write a plain, formatting-free paragraph.
        """
        para = out_doc.add_paragraph(text)
        para.style = out_doc.styles["Normal"]
        for run in para.runs:
            run.font.size = Pt(11)
            run.font.name = "Calibri"

    # ------------------------------------------------------------------
    # TAG NORMALISATION (match DOCX behaviour)
    # ------------------------------------------------------------------

    def _normalise_tags(self, text: str) -> str:
        """
        Ensure canonical anonymisation tags are suffixed with '#'
        in the final DOCX text. This mirrors DOCXProcessor behaviour.
        """
        pattern = re.compile(r"\b(Name|Email|Phone|URL|Date|Org)\b(?!#)")
        return pattern.sub(r"\1#", text)

    # ------------------------------------------------------------------
    # ASCII NORMALISATION
    # ------------------------------------------------------------------

    def _ascii(self, text: str) -> str:
        import unicodedata
        return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")

    # ------------------------------------------------------------------
    # OCR FALLBACK
    # ------------------------------------------------------------------

    def _ocr_fallback(self, img: Image.Image, ctx: AnonymisationContext) -> str:
        """
        Fallback for pages with no text layer: OCR the full page.
        """
        proc_img = preprocess_image(img)
        text = pytesseract.image_to_string(proc_img)
        clean = self.anonymiser.anonymise_text(text, ctx)
        return clean.strip()

    # ------------------------------------------------------------------
    # DIAGRAM OCR
    # ------------------------------------------------------------------

    def _ocr_diagram(self, img: Image.Image) -> str:
        """
        Extract all text from diagrams.

        Uses pytesseract.image_to_data to get word-level OCR, which
        generally gives better textual reconstruction for diagrams than
        a raw image_to_string call.
        """
        proc = preprocess_image(img)

        data = pytesseract.image_to_data(proc, output_type=pytesseract.Output.DICT)

        words = []
        for i in range(len(data["text"])):
            word = data["text"][i].strip()
            if word:
                words.append(word)

        # Fallback: if data-extraction produced nothing, use standard OCR
        if not words:
            return pytesseract.image_to_string(proc)

        return " ".join(words)

    # ------------------------------------------------------------------
    def _insert_redacted_diagram(self, out_doc: Document, raw_text: str, redacted_text: str):
        """
        Insert a diagram placeholder with the (possibly redacted) text
        below it. We do not embed the original image; we keep diagram
        content in text form only, per spec.
        """
        raw = (raw_text or "").strip()
        red = (redacted_text or "").strip()

        if not raw:
            out_doc.add_paragraph("[diagram]")
            return

        if raw == red:
            out_doc.add_paragraph("[diagram: text preserved]")
        else:
            out_doc.add_paragraph("[diagram text redacted]")

        if red:
            self._write_paragraph(out_doc, red)



# ======================================================================
# INDUSTRY DETECTION (shared heuristic)
# ======================================================================

# Cache of (industry, [keywords...])
_INDUSTRY_TABLE = None


def _load_industry_table():
    """\
    Load src/data/industry_keywords.csv as:
        industry, keywords (pipe-separated)
    """
    global _INDUSTRY_TABLE
    if _INDUSTRY_TABLE is not None:
        return _INDUSTRY_TABLE

    csv_path = Path(__file__).parent.parent / "data" / "industry_keywords.csv"
    table = []
    try:
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                keywords = [
                    k.strip().lower()
                    for k in row.get("keywords", "").split("|")
                    if k.strip()
                ]
                industry = row.get("industry", "Unknown").strip()
                if industry and keywords:
                    table.append((industry, keywords))
    except Exception:
        table = []

    _INDUSTRY_TABLE = table
    return _INDUSTRY_TABLE


def guess_industry_from_text(text: str) -> str:
    """Simple keyword-count heuristic over the full text."""
    text_l = (text or "").lower()
    best_industry = None
    best_score = 0

    for industry, keywords in _load_industry_table():
        score = sum(1 for kw in keywords if kw in text_l)
        if score > best_score:
            best_score = score
            best_industry = industry

    return best_industry or "Unknown"


def extract_pdf_date(pdf: fitz.Document, fallback_path: Path) -> str:
    """\
    Try PDF metadata (creationDate/modDate), else filesystem mtime.
    Return YYYYMMDD.
    """
    try:
        meta = pdf.metadata or {}
        raw = meta.get("creationDate") or meta.get("modDate")
        if raw:
            # e.g. D:20240215112230Z -> 20240215
            digits = "".join(c for c in raw if c.isdigit())
            if len(digits) >= 8:
                return digits[:8]
    except Exception:
        pass

    ts = fallback_path.stat().st_mtime
    return datetime.fromtimestamp(ts).strftime("%Y%m%d")


def process_pdf_file(input_path, output_dir):
    """Thin wrapper so BatchRunner can call a simple functional API."""
    if not isinstance(input_path, Path):
        input_path = Path(input_path)
    output_dir = Path(output_dir)

    processor = PDFProcessor()

    # ---- Determine industry & date from the PDF itself ----
    try:
        pdf = fitz.open(str(input_path))
        try:
            # Light, cheap text sample (first page only)
            try:
                first_page_text = pdf[0].get_text("text") or ""
            except Exception:
                first_page_text = ""

            industry = guess_industry_from_text(first_page_text)
            date_str = extract_pdf_date(pdf, input_path)
        finally:
            pdf.close()
    except Exception:
        industry = "Unknown"
        date_str = datetime.now().strftime("%Y%m%d")

    # Normalise industry for filename (no spaces)
    safe_industry = industry.replace(" ", "")

    # Final Echo_* filename
    output_name = f"Echo_{safe_industry}_{date_str}.docx"
    output_path = output_dir / output_name

    # Run the actual processing
    result = processor.process(str(input_path), str(output_path))
    return result