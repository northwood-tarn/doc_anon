# tests/test_batch_logging.py

from pathlib import Path

from docx import Document

from src.core.batch_runner import process_batch


def _make_sample_docx(path: Path, text: str) -> None:
    doc = Document()
    doc.add_paragraph(text)
    doc.save(str(path))


def test_batch_logging_success(tmp_path: Path) -> None:
    # Arrange: input and output dirs
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    out_dir.mkdir()

    # Two simple DOCX files as inputs
    f1 = in_dir / "a.docx"
    f2 = in_dir / "b.docx"
    _make_sample_docx(f1, "Alice emailed alice@example.com.")
    _make_sample_docx(f2, "Bob phoned 0412 345 678 and visited https://example.com.")

    # Act: run the batch processor
    results = process_batch([f1, f2], out_dir)

    # Basic sanity: both files produced a result
    assert len(results) == 2
    assert all(r.status == "ok" for r in results)

    # Find the batch log in the output directory: Batch_YYYYMMDD_HHMM
    logs = list(out_dir.glob("Batch_*"))
    assert logs, "Expected a Batch_YYYYMMDD_HHMM log file to be created."

    # If multiple logs exist (e.g. multiple runs), pick the most recent
    log_path = max(logs, key=lambda p: p.stat().st_mtime)
    assert log_path.exists()

    content = log_path.read_text(encoding="utf-8")

    # 1) It lists the input filenames
    assert str(f1) in content
    assert str(f2) in content

    # 2) It has a Summary: block with correct total
    assert "Summary:" in content
    assert "Total files: 2" in content

    # 3) It has 'Errors: none' when everything is OK
    assert "Errors: none" in content


def test_batch_logging_with_error(tmp_path: Path) -> None:
    # Arrange: input and output dirs
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    out_dir.mkdir()

    # Two valid DOCX files
    good1 = in_dir / "good1.docx"
    good2 = in_dir / "good2.docx"
    _make_sample_docx(good1, "Valid document 1.")
    _make_sample_docx(good2, "Valid document 2.")

    # One invalid PDF file
    bad_pdf = in_dir / "bad.pdf"
    with open(bad_pdf, "w", encoding="utf-8") as f:
        f.write("this is not a real pdf")

    # Act: run the batch processor
    results = process_batch([good1, good2, bad_pdf], out_dir)

    # Assert results length and error presence
    assert len(results) == 3
    assert any(r.status == "error" for r in results)

    # Find the batch log
    logs = list(out_dir.glob("Batch_*"))
    assert logs, "Expected a Batch_YYYYMMDD_HHMM log file to be created."

    log_path = max(logs, key=lambda p: p.stat().st_mtime)
    assert log_path.exists()

    content = log_path.read_text(encoding="utf-8")

    # Check summary and error reporting
    assert "Summary:" in content
    assert "Total files: 3" in content
    assert "Failed: 1" in content
    assert "Errors:" in content
    assert str(bad_pdf) in content
