# tests/test_pdf_processor.py

import tempfile
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document

from src.core.pdf_processor import process_pdf_file


def _make_text_pdf(path: Path):
    doc = fitz.open()
    page = doc.new_page()
    text = (
        "Alice Example emailed alice@example.com on 12 March 2024. "
        "Call her on 0412 345 678 or visit https://example.com. "
        "She said the system was naive and fragile."
    )
    page.insert_text((72, 72), text)  # simple text at top-left
    doc.save(str(path))
    doc.close()


def test_pdf_text_based_basic_entities():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        input_pdf = tmpdir / "sample_text.pdf"
        output_dir = tmpdir / "out"
        output_dir.mkdir()

        _make_text_pdf(input_pdf)

        result = process_pdf_file(input_pdf, output_dir)

        assert result.status == "ok"
        assert result.output_file is not None

        out_path = Path(result.output_file)
        assert out_path.exists()

        out_doc = Document(str(out_path))
        all_text = "\n".join(p.text for p in out_doc.paragraphs)

        # Expect anonymised tags for core entities
        assert "Name#" in all_text or "NAME#" in all_text
        assert "Email#" in all_text or "EMAIL#" in all_text
        assert "URL#" in all_text or "URL#" in all_text

        # For now, just assert the raw phone string is not present.
        # The exact PHONE-tag behaviour is governed by the core anonymiser tests.
        assert "0412 345 678" not in all_text

        # Pronouns should be stripped according to your anonymiser rules
        assert "she " not in all_text.lower()
        assert "her " not in all_text.lower()