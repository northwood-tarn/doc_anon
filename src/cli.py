# src/cli.py
from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .core.docx_processor import process_docx_file
from .core.pdf_processor import process_pdf_file
from .core.types import ProcessResult
from .core.batch_runner import process_batch


def configure_logging(verbosity: int = 0) -> logging.Logger:
    """
    Configure application-wide logging.

    verbosity:
        0 -> INFO
        >=1 -> DEBUG
    """
    level = logging.INFO if verbosity <= 0 else logging.DEBUG

    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    return logging.getLogger("doc_anonymiser")


def _find_latest_batch_log(output_dir: Path) -> Path | None:
    """
    Find the most recently modified Batch_YYYYMMDD_HHMM log file
    in the given output directory, if any.
    """
    candidates = sorted(
        output_dir.glob("Batch_*"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Document anonymiser – simple CLI runner"
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="Input DOCX and PDF files")
    parser.add_argument(
        "-o", "--output-dir", type=Path, default=Path("out"), help="Output directory"
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=4, help="Maximum concurrent workers"
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase log verbosity (-v, -vv)",
    )
    args = parser.parse_args()

    logger = configure_logging(args.verbose)

    def _print_progress(result, stats):
        print(
            f"[{stats.completed}/{stats.total}] "
            f"{result.status.upper()}: {result.input_path.name}"
        )

    results = process_batch(
        args.inputs,
        args.output_dir,
        max_workers=args.jobs,
        progress_cb=_print_progress,
    )

    ok = sum(1 for r in results if r.status == "ok")
    err = sum(1 for r in results if r.status in ("error", "failed"))
    skipped = sum(1 for r in results if r.status == "skipped")

    print(f"\nBatch complete. OK={ok}, Failed={err}, Skipped={skipped}")
    logger.info("Batch complete. OK=%s, Failed=%s, Skipped=%s", ok, err, skipped)

    # Hint the user where to find the batch log file, if present
    latest_log = _find_latest_batch_log(args.output_dir)
    if latest_log is not None:
        print(f"Batch log: {latest_log}")
        logger.info("Batch log written to %s", latest_log)


if __name__ == "__main__":
    main()