# -*- mode: python ; coding: utf-8 -*-

"""
PyInstaller spec file for the Echo Document Anonymiser.

This bundles:
- PySide6 GUI (src/gui/main_window.py)
- spaCy transformer model under src/models/
- Tesseract portable bundle under src/tesseract_win/
- Additional tessdata fallback under src/tessdata/
- All UI files, images, and style sheets under src/ui/
- industry_terms.csv under src/data/

The output is a single-folder distribution under dist/doc_anonymiser/
"""

import sys
import os
from pathlib import Path

# ---------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------
# project_root = repository root
project_root = Path(__file__).resolve().parents[2]
src_dir = project_root / "src"

ui_dir = src_dir / "ui"
models_dir = src_dir / "models"
tessdata_dir = src_dir / "tessdata"
tesseract_win_dir = src_dir / "tesseract_win"
data_dir = src_dir / "data"

# ---------------------------------------------------------------------
# Data collection helpers
# ---------------------------------------------------------------------

def collect_tree(path: Path):
    """Return (source, dest) tuples for PyInstaller datas list."""
    entries = []
    if not path.exists():
        return entries
    for root, dirs, files in os.walk(path):
        for f in files:
            file_path = Path(root) / f
            rel_path = file_path.relative_to(project_root)
            entries.append((str(file_path), str(rel_path.parent)))
    return entries


datas = []
datas += collect_tree(ui_dir)         # UI files, images, QSS
datas += collect_tree(models_dir)     # spaCy model
datas += collect_tree(tessdata_dir)   # fallback tessdata
datas += collect_tree(data_dir)       # industry_terms.csv

# include tesseract.exe and its tessdata if bundled
datas += collect_tree(tesseract_win_dir)

# ---------------------------------------------------------------------
# PySide6 plugin collection
# ---------------------------------------------------------------------

hiddenimports = [
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtCore",
    "PySide6.QtUiTools",
    "PySide6.QtSvg",
    "PySide6.QtPrintSupport",
]

# Let PyInstaller auto-detect Qt plugins
from PyInstaller.utils.hooks import collect_qt_plugins
qt_plugins = collect_qt_plugins()


# ---------------------------------------------------------------------
# EXECUTABLE ENTRY POINT
# ---------------------------------------------------------------------

entry_script = str(src_dir / "gui" / "main_window.py")

a = Analysis(
    [entry_script],
    pathex=[str(src_dir)],
    binaries=[],
    datas=datas + qt_plugins,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="Echo_Anonymiser",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,   # GUI app
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="doc_anonymiser",
)