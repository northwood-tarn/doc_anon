import tempfile
from pathlib import Path

from docx import Document

from src.core.docx_processor import process_docx_file


def _make_sample_docx(path: Path):
    """
    Creates a minimal DOCX containing:
    - A name (should become Name#)
    - An email (Email#)
    - A URL (URL#)
    - A pronoun (should be removed)
    - A dummy image placeholder (we cannot embed real images easily here)
    """
    doc = Document()

    p = doc.add_paragraph()
    p.add_run("John Doe emailed alice@example.com yesterday. ")
    p.add_run("He then visited https://example.com for details.")

    # Add second paragraph to test consistency
    doc.add_paragraph("She said the system was naïve and fragile.")

    # Add a table
    table = doc.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)
    cell.text = "Visit https://another-site.com now."

    # Save
    doc.save(str(path))


def test_docx_processing_basic_entities():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)

        input_doc = tmpdir / "sample.docx"
        output_dir = tmpdir / "out"
        output_dir.mkdir()

        # Create the sample input DOCX
        _make_sample_docx(input_doc)

        # Run processor
        result = process_docx_file(input_doc, output_dir)

        assert result.status == "ok"
        assert result.output_file is not None

        out_path = Path(result.output_file)
        assert out_path.exists()

        # Load the resulting DOCX
        out_doc = Document(str(out_path))

        # Extract all text for assertions
        all_text = "\n".join(p.text for p in out_doc.paragraphs)

        # --- Entity replacements ---
        assert "Name#" in all_text or "NAME#" in all_text   # system may uppercase or not
        assert "Email#" in all_text
        assert "URL#" in all_text

        # --- Pronouns removed ---
        # Should not contain 'He', 'She', 'he', 'she'
        forbidden = [" He ", " he ", " She ", " she "]
        assert all(f not in all_text for f in forbidden)

        # --- ASCII normalisation ---
        assert "naive" in all_text   # naïve -> naive

        # --- Table content processed ---
        assert "another-site" not in all_text
        assert "URL#" in all_text

        # Ensure no page breaks appear literally
        assert "<w:br" not in out_doc._part.blob.decode("utf-8", errors="ignore")