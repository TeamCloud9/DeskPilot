"""Interactive PySide6 desktop window for DeskPilot."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import AppConfig
from core.diagnostics import DiagnosticReport, run_startup_diagnostics
from core.execution_manager import ExecutionManager, PlannedOperation
from core.output_manager import ExecutionResult
from safety.confirmation import ConfirmationDecision
from ui.confirmation_panel import ConfirmationPanel
from ui.file_browser import FileBrowserWidget
from ui.history_panel import HistoryPanel


class _WorkerSignals(QObject):
    """Qt signals emitted by background QRunnable tasks."""

    finished = Signal(object)
    failed = Signal(str)


class _FunctionWorker(QRunnable):
    """Runs a callable off the main Qt UI thread."""

    def __init__(self, fn: Callable[[], Any]) -> None:
        super().__init__()
        self._fn = fn
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            result = self._fn()
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.finished.emit(result)


class MainWindow(QMainWindow):
    """Interactive DeskPilot desktop application window."""

    def __init__(
        self,
        config: AppConfig,
        initial_report: DiagnosticReport,
        diagnostic_runner: Callable[[AppConfig], DiagnosticReport] = run_startup_diagnostics,
        execution_manager_factory: Callable[[Path, AppConfig], ExecutionManager] | None = None,
    ) -> None:
        super().__init__()
        self._config = config
        self._config.ensure_directories()
        self._diagnostic_runner = diagnostic_runner
        self._manager_factory = execution_manager_factory or (
            lambda root, cfg: ExecutionManager(root, config=cfg)
        )
        self._project_root = Path(config.workspace_dir).resolve()
        self._execution_manager = self._manager_factory(self._project_root, self._config)
        self._thread_pool = QThreadPool.globalInstance()
        self._pending_plan: PlannedOperation | None = None
        self._last_instruction: str = ""

        self.setWindowTitle(f"{config.app_name} ({config.version})")
        self.setMinimumSize(960, 640)

        root = QWidget()
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # Top workspace & model bar
        top_bar = QHBoxLayout()
        self._workspace_label = QLabel(f"Workspace: {self._project_root}")
        self._workspace_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        top_bar.addWidget(self._workspace_label, stretch=1)

        browse_btn = QPushButton("Select Folder...")
        browse_btn.clicked.connect(self.choose_workspace)
        top_bar.addWidget(browse_btn)

        model_label = QLabel(f"Ollama: {config.ollama_base_url} ({config.ollama_model})")
        model_label.setStyleSheet("color: #555;")
        top_bar.addWidget(model_label)
        main_layout.addLayout(top_bar)

        # Prompt input bar
        prompt_bar = QHBoxLayout()
        self._prompt_input = QLineEdit()
        self._prompt_input.setPlaceholderText(
            "Enter a plain-language file instruction (e.g., 'List files' or 'Merge a.pdf and b.pdf into out.pdf')..."
        )
        self._prompt_input.returnPressed.connect(self.submit_instruction)
        prompt_bar.addWidget(self._prompt_input, stretch=1)

        self._run_btn = QPushButton("Run")
        self._run_btn.setStyleSheet("font-weight: 600; padding: 6px 16px;")
        self._run_btn.clicked.connect(self.submit_instruction)
        prompt_bar.addWidget(self._run_btn)
        main_layout.addLayout(prompt_bar)

        self._status_label = QLabel("Ready")
        self._status_label.setStyleSheet("font-weight: 600;")
        main_layout.addWidget(self._status_label)

        # Main splitter: left file browser | right output + confirmation
        splitter = QSplitter(Qt.Horizontal)

        self._file_browser = FileBrowserWidget(self._project_root)
        splitter.addWidget(self._file_browser)

        right_pane = QWidget()
        right_layout = QVBoxLayout(right_pane)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        self._confirmation_panel = ConfirmationPanel()
        self._confirmation_panel.approved.connect(self._on_write_approved)
        self._confirmation_panel.cancelled.connect(self._on_write_cancelled)
        right_layout.addWidget(self._confirmation_panel)

        self._result_view = QTextEdit()
        self._result_view.setReadOnly(True)
        self._result_view.setStyleSheet("font-family: Consolas, Menlo, monospace; font-size: 12px;")
        self._result_view.setPlaceholderText("Operation results and extracted data will appear here.")
        right_layout.addWidget(self._result_view, stretch=1)

        splitter.addWidget(right_pane)
        splitter.setSizes([320, 620])
        main_layout.addWidget(splitter, stretch=2)

        # Bottom tabs: History & Diagnostics
        tabs = QTabWidget()
        self._history_panel = HistoryPanel(self._config.history_file)
        tabs.addTab(self._history_panel, "Operation History")

        diag_tab = QWidget()
        diag_layout = QVBoxLayout(diag_tab)
        self._report_view = QTextEdit()
        self._report_view.setReadOnly(True)
        self._report_view.setStyleSheet("font-family: Consolas, Menlo, monospace; font-size: 12px;")
        diag_layout.addWidget(self._report_view, stretch=1)

        diag_btns = QHBoxLayout()
        refresh_diag_btn = QPushButton("Re-run Diagnostics")
        refresh_diag_btn.clicked.connect(self.refresh_diagnostics)
        diag_btns.addWidget(refresh_diag_btn)
        diag_btns.addStretch(1)
        diag_layout.addLayout(diag_btns)
        tabs.addTab(diag_tab, "Startup Diagnostics")

        main_layout.addWidget(tabs, stretch=1)

        self.setCentralWidget(root)
        self._apply_report(initial_report)

    def choose_workspace(self) -> None:
        """Open a directory picker and switch the active DeskPilot workspace."""
        selected = QFileDialog.getExistingDirectory(
            self, "Select DeskPilot Workspace Folder", str(self._project_root)
        )
        if not selected:
            return
        self.set_workspace(Path(selected))

    def set_workspace(self, new_root: Path) -> None:
        """Switch the active workspace root and refresh file browser & ExecutionManager."""
        resolved = Path(new_root).resolve()
        self._project_root = resolved
        self._workspace_label.setText(f"Workspace: {resolved}")
        self._execution_manager = self._manager_factory(resolved, self._config)
        self._file_browser.refresh(resolved)
        self._confirmation_panel.clear_request()
        self._pending_plan = None
        self._status_label.setText(f"Workspace changed to {resolved.name}")

    def submit_instruction(self) -> None:
        """Dispatch the user's instruction to a background worker thread."""
        instruction = self._prompt_input.text().strip()
        if not instruction:
            return
        self._last_instruction = instruction
        self._confirmation_panel.clear_request()
        self._set_busy(True, "Interpreting instruction via local Ollama...")

        worker = _FunctionWorker(lambda: self._execution_manager.plan_instruction(instruction))
        worker.signals.finished.connect(self._on_plan_finished)
        worker.signals.failed.connect(self._on_worker_error)
        self._thread_pool.start(worker)

    def _on_plan_finished(self, plan: PlannedOperation) -> None:
        if plan.status == "clarification":
            self._set_busy(False, "Clarification Needed")
            self._result_view.setPlainText(
                f"Clarification needed:\n{plan.clarification_question}"
            )
            return

        if plan.status == "ready_read" and plan.validated_request is not None:
            self._status_label.setText(f"Running read operation: {plan.validated_request.intent}...")
            validated = plan.validated_request
            instruction = self._last_instruction
            worker = _FunctionWorker(
                lambda: self._execution_manager.execute_read(validated, instruction=instruction)
            )
            worker.signals.finished.connect(self._on_execution_finished)
            worker.signals.failed.connect(self._on_worker_error)
            self._thread_pool.start(worker)
            return

        if (
            plan.status == "awaiting_confirmation"
            and plan.confirmation_request is not None
            and plan.validated_request is not None
        ):
            self._pending_plan = plan
            self._set_busy(False, f"Awaiting confirmation for '{plan.validated_request.intent}'")
            self._confirmation_panel.load_request(plan.confirmation_request, self._project_root)
            return

        self._set_busy(False, "Unexpected planning state")

    def _on_write_approved(self, decision: ConfirmationDecision) -> None:
        plan = self._pending_plan
        self._pending_plan = None
        if plan is None or plan.validated_request is None or plan.confirmation_request is None:
            return

        validated = plan.validated_request
        conf_req = plan.confirmation_request
        instruction = self._last_instruction
        self._set_busy(True, f"Executing write operation: {validated.intent}...")

        worker = _FunctionWorker(
            lambda: self._execution_manager.execute_write(
                validated, conf_req, decision, instruction=instruction
            )
        )
        worker.signals.finished.connect(self._on_execution_finished)
        worker.signals.failed.connect(self._on_worker_error)
        self._thread_pool.start(worker)

    def _on_write_cancelled(self, request_id: str) -> None:
        self._pending_plan = None
        self._set_busy(False, "Write operation cancelled by user")
        self._result_view.setPlainText(
            f"Write operation cancelled (request {request_id[:8]}). No files were modified."
        )

    def _on_execution_finished(self, result: ExecutionResult) -> None:
        self._set_busy(False, f"Completed: {result.intent}")
        lines = [
            f"Operation: {result.intent} [{result.operation_type.upper()}]",
            f"Summary:   {result.summary}",
        ]
        if result.output_paths:
            lines.append("Outputs:")
            for p in result.output_paths:
                lines.append(f"  - {p}")
        if result.backup_paths:
            lines.append("Backups:")
            for p in result.backup_paths:
                lines.append(f"  - {p}")
        if result.data is not None:
            lines.append("\nData:")
            lines.append(json.dumps(result.data, indent=2, default=str))

        self._result_view.setPlainText("\n".join(lines))
        self._file_browser.refresh(self._project_root)
        self._history_panel.add_entry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            intent=result.intent,
            operation_type=result.operation_type,
            success=result.success,
            summary=result.summary,
        )

    def _on_worker_error(self, message: str) -> None:
        self._set_busy(False, "Error")
        self._result_view.setPlainText(f"Error:\n{message}")

    def _set_busy(self, busy: bool, status_text: str) -> None:
        self._run_btn.setEnabled(not busy)
        self._prompt_input.setEnabled(not busy)
        self._status_label.setText(status_text)

    def refresh_diagnostics(self) -> None:
        """Re-run startup checks and update the diagnostic panel."""
        report = self._diagnostic_runner(self._config)
        self._apply_report(report)

    def _apply_report(self, report: DiagnosticReport) -> None:
        if report.is_ready:
            self._status_label.setText("Ready (Environment Ready)")
        else:
            self._status_label.setText("Setup Action Required (see Startup Diagnostics tab)")
        self._report_view.setPlainText(report.format_report())


def launch_gui(config: AppConfig, report: DiagnosticReport) -> int:
    """Start the PySide6 application event loop."""
    app = QApplication.instance() or QApplication(sys.argv)
    window = MainWindow(config=config, initial_report=report)
    window.show()
    return app.exec()
