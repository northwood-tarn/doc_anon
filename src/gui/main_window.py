import sys
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QFileDialog,
    QMessageBox,
    QWidget,
    QPushButton,
    QLabel,
    QProgressBar,
)
from PySide6.QtUiTools import QUiLoader
from PySide6.QtCore import QFile
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QFontDatabase, QFont, QPixmap
from PySide6.QtCore import Qt, QObject, QThread, Signal, Slot

from src.core.batch_runner import process_batch

import src.gui.resources_rc

class BatchWorker(QObject):
    """
    Worker object to run process_batch off the UI thread.

    Emits:
      finished(results: list) when the batch is done.
      progress(processed: int, total: int) for UI progress updates.
    """
    finished = Signal(list)
    progress = Signal(int, int)  # processed, total

    def __init__(self, files, output_dir: Path):
        super().__init__()
        self._files = [Path(f) for f in files]
        self._output_dir = Path(output_dir)

    def run(self):
        # Callback used by batch_runner to report progress.
        def progress_cb(processed: int, total: int) -> None:
            # This is called in the worker thread; emit a Qt signal so
            # the main thread can safely update the UI.
            self.progress.emit(processed, total)

        # Single batch call, reusing existing batch_runner logic.
        results = process_batch(self._files, self._output_dir, progress_cb=progress_cb)
        self.finished.emit(results)

def load_main_window_ui(window: QMainWindow, ui_path: Path) -> None:
    """
    Load the main_window.ui (a QMainWindow-based .ui) and attach its
    central widget to this window.
    """
    loader = QUiLoader()
    ui_file = QFile(str(ui_path))
    if not ui_file.open(QFile.ReadOnly):
        raise RuntimeError(f"Unable to open UI file: {ui_path}")

    try:
        loaded = loader.load(ui_file, window)
    finally:
        ui_file.close()

    if loaded is None:
        raise RuntimeError(f"Failed to load UI file: {ui_path}")

    # Take the central widget from the loaded UI and use it on our window
    central = loaded.findChild(QWidget, "centralwidget")
    if central is not None:
        window.setCentralWidget(central)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        # Load the .ui designed in Qt Designer
        ui_path = Path(__file__).parent.parent / "ui" / "main_window.ui"
        load_main_window_ui(self, ui_path)

        # Bind widgets by their objectName from the .ui
        self.lblTitle = self.findChild(QLabel, "lblTitle")
        self.btnSelectFiles = self.findChild(QPushButton, "btnSelectFiles")
        self.progressBatch = self.findChild(QProgressBar, "progressBatch")

        # Summary widget (could be a QLabel or a text box named txtSummary)
        self.txtSummary = self.findChild(QWidget, "txtSummary")
        if self.txtSummary is None:
            # Backwards-compatibility: older UI might still use lblSummary
            self.txtSummary = self.findChild(QLabel, "lblSummary")

        # Set up window appearance and global styles
        self._configure_window()
        self._load_fonts()
        self._apply_global_styles()
        self._apply_background()

        self._current_thread: QThread | None = None
        self._worker: BatchWorker | None = None

        # Wire up button if present
        if self.btnSelectFiles is not None:
            self.btnSelectFiles.clicked.connect(self.on_select_files_clicked)

        # Initial state for progress + summary if present
        if self.progressBatch is not None:
            self.progressBatch.setMinimum(0)
            self.progressBatch.setMaximum(100)
            self.progressBatch.setValue(0)

        self._set_summary_text("Files: 0  |  Errors: 0")

    # ------------------------------------------------------------------ GUI setup

    def _configure_window(self) -> None:
        """
        Basic window chrome: fixed size, title, and only a Close button.
        """
        self.setWindowTitle("Document Anonymiser")

        # Fixed size: 349 x 519 px
        self.setFixedSize(349, 519)

        # Only show the title bar + close button (no minimise/maximise)
        self.setWindowFlags(
        Qt.Window
        | Qt.CustomizeWindowHint
        | Qt.WindowTitleHint
        | Qt.WindowCloseButtonHint
    )

    def _load_fonts(self):
        """
        Load Roboto if you bundle it.

        Place Roboto-Regular.ttf in something like:
          project_root/fonts/Roboto-Regular.ttf
        and adjust the path below.
        """
        font_path = (
            Path(__file__)
            .parent.parent.parent
            / "fonts"
            / "Roboto-Regular.ttf"
        )
        if font_path.exists():
            QFontDatabase.addApplicationFont(str(font_path))
            QApplication.instance().setFont(QFont("Roboto"))

    def _apply_global_styles(self):
        """
        Ensure white text and thin white controls over the background.
        Most of the look should come from the .ui stylesheets, but this
        ensures a consistent baseline.
        """
        self.setStyleSheet(
            """
            QWidget {
                color: white;
            }

            QPushButton {
                background-color: transparent;
                border: 1px solid white;
                border-radius: 4px;
                padding: 6px 18px;
            }

            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.1);
            }

            QPushButton:pressed {
                background-color: rgba(255, 255, 255, 0.2);
            }

            QProgressBar {
                background-color: rgba(255, 255, 255, 0.2);
                border: 1px solid white;
                border-radius: 3px;
                height: 8px;
                text-align: center;
            }

            QProgressBar::chunk {
                background-color: white;
                border-radius: 2px;
            }
            """
        )

    def _apply_background(self) -> None:
        """
        Place a QLabel behind the UI and draw the background image there,
        avoiding reliance on stylesheets/resources for the window background.
        """
        # Try a few common names; stop at the first that exists.
        ui_dir = Path(__file__).parent.parent / "ui"
        candidates = [
            ui_dir / "background.png",
            ui_dir / "background.jpg",
            ui_dir / "background.jpeg",
        ]

        bg_path = next((p for p in candidates if p.exists()), None)
        if bg_path is None:
            return  # No background found; fail silently.

        pixmap = QPixmap(str(bg_path))
        if pixmap.isNull():
            return  # Image failed to load; fail silently.

        # Create a label that covers the whole window and sits behind everything.
        self._bg_label = QLabel(self)
        self._bg_label.setPixmap(pixmap)
        self._bg_label.setScaledContents(True)
        self._bg_label.lower()
        self._bg_label.resize(self.size())

    def resizeEvent(self, event):
        """
        Ensure the background label always matches the window size.
        """
        super().resizeEvent(event)
        bg_label = getattr(self, "_bg_label", None)
        if bg_label is not None:
            bg_label.resize(self.size())

    def _set_summary_text(self, text: str) -> None:
        """
        Safely update the summary widget, whether it's a QLabel (lblSummary)
        or a text box (txtSummary).
        """
        widget = getattr(self, "txtSummary", None)
        if widget is None:
            return

        # QTextEdit / QPlainTextEdit style widgets
        if hasattr(widget, "setPlainText"):
            widget.setPlainText(text)
        # QLabel / QLineEdit style widgets
        elif hasattr(widget, "setText"):
            widget.setText(text)

    # ------------------------------------------------------------------ Actions

    def on_select_files_clicked(self):
        """
        Let the user pick a folder. All .docx/.pdf files in that folder
        will be processed, and outputs + batch log will be written back
        into the same folder.
        """
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select folder containing documents",
            "",
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks,
        )

        if not folder:
            return

        folder_path = Path(folder)

        # Collect .docx and .pdf files in the selected folder (non-recursive)
        files = [
            str(p)
            for p in folder_path.iterdir()
            if p.is_file() and p.suffix.lower() in {".docx", ".pdf"}
        ]

        if not files:
            QMessageBox.information(
                self,
                "No documents found",
                "The selected folder does not contain any .docx or .pdf files.",
            )
            return

        # Use the selected folder as the output directory
        output_dir = folder_path

        # Kick off processing for all discovered files
        self.start_batch(files, output_dir)

    def start_batch(self, files, output_dir: Path):
        """Kick off background batch processing."""
        if self._current_thread is not None:
            QMessageBox.warning(
                self,
                "Batch running",
                "A batch is already in progress.",
            )
            return

        # Reset UI for a determinate batch
        total = len(files)
        self.progressBatch.setRange(0, max(1, total))
        self.progressBatch.setValue(0)
        self._set_summary_text(f"Files: 0/{total}  |  Errors: 0")
        self.btnSelectFiles.setEnabled(False)

        # Prepare worker + thread
        self._current_thread = QThread(self)
        self._worker = BatchWorker(files, output_dir)
        self._worker.moveToThread(self._current_thread)

        self._current_thread.started.connect(self._worker.run)
        self._worker.progress.connect(self.on_batch_progress)
        self._worker.finished.connect(self.on_batch_finished)
        self._worker.finished.connect(self._current_thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._current_thread.finished.connect(self._thread_cleaned_up)

        self._current_thread.start()

    def _thread_cleaned_up(self):
        self._current_thread.deleteLater()
        self._current_thread = None
        self._worker = None

    @Slot(int, int)
    def on_batch_progress(self, processed: int, total: int) -> None:
        """
        Update the progress bar and summary as files are processed.
        """
        if total <= 0:
            return

        self.progressBatch.setRange(0, total)
        self.progressBatch.setValue(processed)
        # We don't know the final error count yet, so show 0 for now; on_batch_finished will correct it.
        self._set_summary_text(f"Files: {processed}/{total}  |  Errors: 0")

    def on_batch_finished(self, results):
        """Update UI once the batch is done."""
        total = len(results)
        errors = sum(1 for r in results if getattr(r, "status", "") == "error")

        # Finalise the progress bar at 100% of total
        self.progressBatch.setRange(0, max(1, total))
        self.progressBatch.setValue(total)

        # Show summary in the main window instead of a pop-up
        if errors:
            self._set_summary_text(f"Files: {total}/{total}  |  Errors: {errors}")
        else:
            self._set_summary_text(f"Files: {total}/{total}  |  Errors: none")

        self.btnSelectFiles.setEnabled(True)


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()