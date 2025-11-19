# src/runtime_paths.py
"""
Runtime path helpers for packaged / development environments.

These functions let us locate:
- models/        (spaCy models)
- tesseract_win/ (portable Tesseract bundle: tesseract.exe + tessdata/)
- tessdata/      (optional fallback Tesseract language files)

They work both:
- in development (running from source), and
- in a PyInstaller-frozen app (using sys._MEIPASS).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional


def _base_path() -> Path:
    """Return the base directory for resources."""
    # PyInstaller-frozen app
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]

    # Source checkout: assume this file lives in src/
    return Path(__file__).resolve().parent.parent


def models_dir() -> Path:
    return _base_path() / "models"


def tessdata_dir() -> Path:
    return _base_path() / "tessdata"


def tesseract_win_dir() -> Path:
    """
    Optional: if you later add a portable Tesseract bundle under
    src/tesseract_win on the build machine, this is where it will appear.
    """
    return _base_path() / "tesseract_win"


def tesseract_executable() -> Optional[Path]:
    """
    Best-effort guess for tesseract.exe location.
    - Prefer bundled tesseract_win/tesseract.exe if it exists.
    - Otherwise, return None (system PATH must provide tesseract).
    """
    # Common portable layouts:
    candidates = [
        tesseract_win_dir() / "tesseract.exe",
        tesseract_win_dir() / "bin" / "tesseract.exe",
    ]

    for c in candidates:
        if c.exists():
            return c

    return None


def configure_tesseract_env() -> None:
    """
    Configure pytesseract to use our bundled tesseract.exe (if present)
    and set TESSDATA_PREFIX so it can find tessdata.

    Priority:
    1. If tesseract_win/ exists and contains tesseract.exe, use that and its tessdata/.
    2. Otherwise, fall back to src/tessdata if present.
    3. Otherwise, rely on system-installed Tesseract (PATH).
    """
    try:
        import pytesseract  # type: ignore
    except Exception:
        # If pytesseract isn't available, nothing to configure.
        return

    exe = tesseract_executable()
    if exe is not None:
        # Point pytesseract at the bundled tesseract.exe
        pytesseract.pytesseract.tesseract_cmd = str(exe)

        # Ensure the directory containing tesseract.exe is on PATH
        exe_dir = exe.parent
        current_path = os.environ.get("PATH", "")
        if str(exe_dir) not in current_path.split(os.pathsep):
            os.environ["PATH"] = str(exe_dir) + os.pathsep + current_path

        # Prefer tessdata/ next to the bundled exe
        bundled_tessdata = exe_dir / "tessdata"
        if bundled_tessdata.exists():
            os.environ["TESSDATA_PREFIX"] = str(bundled_tessdata)
            return

    # Fallback: src/tessdata under the base path
    td = tessdata_dir()
    if td.exists():
        os.environ.setdefault("TESSDATA_PREFIX", str(td))
    # If that also doesn't exist, we rely on a system-wide Tesseract installation.