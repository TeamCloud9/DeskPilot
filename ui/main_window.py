"""Minimal Phase 2 PySide6 shell window for DeskPilot.

Displays runtime configuration and startup diagnostic status without
implementing file operations yet.
"""

from __future__ import annotations

import sys
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import AppConfig
from core.diagnostics import DiagnosticReport, run_startup_diagnostics


class MainWindow(QMainWindow):
    """Minimal DeskPilot Phase 2 desktop window."""

    def __init__(
        self,
        config: AppConfig,
        initial_report: DiagnosticReport,
        diagnostic_runner: Callable[[AppConfig], DiagnosticReport] = run_startup_diagnostics,
    ) -> None:
        super().__init__()
        self._config = config
        self._diagnostic_runner = diagnostic_runner

        self.setWindowTitle(f"{config.app_name} ({config.version})")
        self.setMinimumSize(720, 480)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        title = QLabel("DeskPilot — Local AI File Assistant (Phase 2 Setup)")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)

        meta = QLabel(
            f"Workspace: {config.workspace_dir}\n"
            f"Local Ollama API: {config.ollama_base_url} | Model: {config.ollama_model}\n"
            f"Log File: {config.log_file}"
        )
        meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(meta)

        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        layout.addWidget(divider)

        self._status_label = QLabel()
        self._status_label.setStyleSheet("font-weight: 600;")
        layout.addWidget(self._status_label)

        self._report_view = QTextEdit()
        self._report_view.setReadOnly(True)
        self._report_view.setStyleSheet("font-family: Consolas, Menlo, monospace; font-size: 12px;")
        layout.addWidget(self._report_view, stretch=1)

        buttons = QHBoxLayout()
        refresh_btn = QPushButton("Re-run Diagnostics")
        refresh_btn.clicked.connect(self.refresh_diagnostics)
        buttons.addWidget(refresh_btn)
        buttons.addStretch(1)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

        self.setCentralWidget(root)
        self._apply_report(initial_report)

    def refresh_diagnostics(self) -> None:
        """Re-run startup checks and update the diagnostic panel."""
        report = self._diagnostic_runner(self._config)
        self._apply_report(report)

    def _apply_report(self, report: DiagnosticReport) -> None:
        if report.is_ready:
            self._status_label.setText("Status: Environment Ready")
        else:
            self._status_label.setText("Status: Setup Action Required (see details below)")
        self._report_view.setPlainText(report.format_report())


def launch_gui(config: AppConfig, report: DiagnosticReport) -> int:
    """Start the minimal PySide6 application event loop."""
    app = QApplication.instance() or QApplication(sys.argv)
    window = MainWindow(config=config, initial_report=report)
    window.show()
    return app.exec()
