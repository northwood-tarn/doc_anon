from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Union
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from .types import ProcessResult
from .docx_processor import process_docx_file
from .pdf_processor import process_pdf_file


PathLike = Union[str, Path]


@dataclass
class BatchStats:
    """
    Aggregate stats for a batch run.

    total      – number of files scheduled
    completed  – number of files finished (any status)
    succeeded  – files processed with status == "ok"
    failed     – files processed with status == "error" (or similar)
    skipped    – files intentionally or automatically skipped
    """
    total: int
    completed: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0


# progress_cb is called after each file completes: (completed, total)
ProgressCallback = Callable[[int, int], None]


def _dispatch_single_file(input_path: Path, output_dir: Path) -> ProcessResult:
    """
    Route a single file to the right processor based on extension.

    The individual processors are responsible for:
      • creating the final output filename (inside output_dir)
      • returning a ProcessResult describing what happened
    """
    suffix = input_path.suffix.lower()
    output_dir.mkdir(parents=True, exist_ok=True)

    if suffix == ".docx":
        return process_docx_file(input_path, output_dir)
    elif suffix == ".pdf":
        return process_pdf_file(input_path, output_dir)
    else:
        # Unsupported type – report as skipped
        return ProcessResult(
            input_path=input_path,
            output_path=None,
            status="skipped",
            error=f"Unsupported file type: {suffix or 'none'}",
        )


def process_batch(
    files: Iterable[PathLike],
    output_dir: Path,
    progress_cb: Optional[ProgressCallback] = None,
) -> List[ProcessResult]:
    """
    Process a batch of files (DOCX/PDF) into an output directory.

    - Normalises inputs to Paths
    - Runs DOCX/PDF processing in a thread pool
    - Returns a list of ProcessResult objects
    - Optionally calls `progress_cb(completed, total)` after each file completes
      so the CLI/UI can update per-file and overall progress.
    """
    out_dir_path = Path(output_dir)
    file_list = [Path(f) for f in files]
    stats = BatchStats(total=len(file_list))
    results: List[ProcessResult] = []
    log_entries = []

    if not file_list:
        return results

    # Determine a sensible worker count (up to 4 threads, at least 1)
    max_workers = min(4, len(file_list)) if len(file_list) > 0 else 1

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {
            executor.submit(_dispatch_single_file, path, out_dir_path): path
            for path in file_list
        }

        for future in as_completed(future_map):
            path = future_map[future]
            completed_at = datetime.now().isoformat(timespec="seconds")
            try:
                result = future.result()
            except Exception as exc:
                # Hard failure in a worker – wrap as an error ProcessResult
                result = ProcessResult(
                    input_path=path,
                    output_path=None,
                    status="error",
                    error=str(exc),
                )

            results.append(result)

            log_entries.append(
                {
                    "input": str(path),
                    "status": result.status,
                    "output": str(result.output_path) if getattr(result, "output_path", None) else "",
                    "error": result.error or "",
                    "timestamp": completed_at,
                }
            )

            # Update stats
            stats.completed += 1
            if result.status == "ok":
                stats.succeeded += 1
            elif result.status == "error":
                stats.failed += 1
            else:
                # treat anything non-ok/non-error as skipped
                stats.skipped += 1

            # Notify UI/CLI if requested (completed, total)
            if progress_cb is not None:
                progress_cb(stats.completed, stats.total)

    # After processing all files, write batch log into the output directory
    _write_batch_log(
        file_list=file_list,
        entries=log_entries,
        stats=stats,
        output_dir=out_dir_path,
    )

    return results


# Helper to write batch log after processing
def _write_batch_log(
    file_list: List[Path],
    entries: List[dict],
    stats: BatchStats,
    output_dir: Path,
) -> None:
    """
    Write a per-batch log file into the output directory.

    Filename format: Batch_YYYYMMDD_HHMM (24-hour time, no extension),
    containing:
      - the list of input files,
      - compact per-file processing info,
      - a summary of any errors at the bottom (or 'Errors: none').
    """
    if not file_list:
        return

    now = datetime.now()
    ts_name = now.strftime("%Y%m%d_%H%M")
    log_path = output_dir / f"Batch_{ts_name}"

    lines: List[str] = []

    # 1) List of input files
    lines.append("Input files:")
    for p in file_list:
        lines.append(str(p))
    lines.append("")

    # 2) Summary stats
    lines.append("Summary:")
    lines.append(f"Total files: {stats.total}")
    lines.append(f"Succeeded: {stats.succeeded}")
    lines.append(f"Failed: {stats.failed}")
    lines.append(f"Skipped: {stats.skipped}")
    lines.append("")

    # 3) Per-file compact info
    lines.append("Per-file results:")
    lines.append("timestamp\tstatus\tinput_file\toutput_file\tmessage")
    for e in entries:
        msg = (e.get("error") or "").replace("\n", " ").replace("\t", " ")
        lines.append(
            f"{e.get('timestamp','')}\t{e.get('status','')}\t{e.get('input','')}\t{e.get('output','')}\t{msg}"
        )
    lines.append("")

    # 4) Error summary
    error_entries = [e for e in entries if e.get("status") == "error"]
    if error_entries:
        lines.append("Errors:")
        for e in error_entries:
            msg = (e.get("error") or "").replace("\n", " ").replace("\t", " ")
            lines.append(f"{e.get('input','')}\t{msg}")
    else:
        lines.append("Errors: none")

    log_path.write_text("\n".join(lines), encoding="utf-8")