"""Automated PySide6 UI tests for DeskPilot panels and MainWindow."""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from config import AppConfig
from core.diagnostics import DiagnosticCheck, DiagnosticReport
from core.execution_manager import ExecutionManager, PlannedOperation
from core.intent_parser import IntentEnvelope
from core.output_manager import ExecutionResult
from safety.confirmation import ConfirmationDecision, ConfirmationRequest
from ui.confirmation_panel import ConfirmationPanel
from ui.file_browser import FileBrowserWidget
from ui.history_panel import HistoryPanel
from ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _dummy_report() -> DiagnosticReport:
    return DiagnosticReport(
        checks=(DiagnosticCheck("Python Version", "PASS", "OK"),),
        missing_packages=(),
        available_models=("qwen2.5:3b",),
    )


def test_file_browser_populates_and_skips_protected_dirs(
    qapp: QApplication, tmp_path: Path
) -> None:
    (tmp_path / "report.pdf").write_bytes(b"pdf")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("hidden", encoding="utf-8")
    (tmp_path / ".deskpilot_backups").mkdir()
    (tmp_path / ".deskpilot_backups" / "bak.pdf").write_bytes(b"bak")

    browser = FileBrowserWidget(tmp_path)
    assert browser._tree.topLevelItemCount() == 1
    assert browser._tree.topLevelItem(0).text(0) == "report.pdf"


def test_confirmation_panel_approve_and_cancel_signals(
    qapp: QApplication, tmp_path: Path
) -> None:
    src = tmp_path / "a.pdf"
    out = tmp_path / "merged.pdf"
    src.write_bytes(b"a")
    out.write_bytes(b"existing")

    panel = ConfirmationPanel()
    req = ConfirmationRequest(
        request_id="req-123",
        intent="merge_pdfs",
        description="Merge PDFs",
        operation_type="write",
        source_files=(src,),
        proposed_outputs=(out,),
        collisions=(out,),
    )
    panel.load_request(req, tmp_path)
    assert panel._collision_banner.isVisible() is True

    decisions: list[ConfirmationDecision] = []
    panel.approved.connect(decisions.append)
    panel._radio_custom.setChecked(True)
    panel._custom_name_input.setText("final_custom.pdf")
    panel._on_approve()

    assert len(decisions) == 1
    assert decisions[0].approved is True
    assert decisions[0].save_mode == "custom_name"
    assert decisions[0].custom_output_name == "final_custom.pdf"

    cancelled_ids: list[str] = []
    panel.cancelled.connect(cancelled_ids.append)
    panel.load_request(req, tmp_path)
    panel._on_cancel()
    assert cancelled_ids == ["req-123"]


def test_history_panel_loads_jsonl_and_adds_entries(
    qapp: QApplication, tmp_path: Path
) -> None:
    history_file = tmp_path / "history.jsonl"
    history_file.write_text(
        json.dumps(
            {
                "timestamp_utc": "2026-12-12T10:00:00+00:00",
                "intent": "list_files",
                "operation_type": "read",
                "success": True,
                "summary": "Listed 2 file(s).",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    panel = HistoryPanel(history_file)
    assert panel._table.rowCount() == 1
    assert panel._table.item(0, 1).text() == "list_files"

    panel.add_entry(
        timestamp="2026-12-12T10:05:00+00:00",
        intent="merge_pdfs",
        operation_type="write",
        success=True,
        summary="Merged 2 PDFs.",
    )
    assert panel._table.rowCount() == 2
    assert panel._table.item(0, 1).text() == "merge_pdfs"


def test_main_window_handles_clarification_confirmation_and_execution(
    qapp: QApplication, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    cfg.ensure_directories()

    class StubManager:
        def __init__(self) -> None:
            self.write_called = False

        def plan_instruction(self, instruction: str) -> PlannedOperation:
            raise AssertionError("Not used directly in handler unit test")

        def execute_write(self, validated, conf_req, decision, instruction="") -> ExecutionResult:
            self.write_called = True
            return ExecutionResult(
                success=True,
                intent="merge_pdfs",
                operation_type="write",
                summary="Merged 2 PDFs.",
                output_paths=(tmp_path / "out.pdf",),
            )

    stub = StubManager()
    window = MainWindow(
        config=cfg,
        initial_report=_dummy_report(),
        diagnostic_runner=lambda c: _dummy_report(),
        execution_manager_factory=lambda root, c: stub,  # type: ignore[arg-type]
    )

    # Clarification flow
    window._on_plan_finished(
        PlannedOperation(
            status="clarification",
            envelope=IntentEnvelope(
                intent=None,
                operation_type="read",
                files=[],
                parameters={},
                requires_confirmation=False,
                clarification_needed=True,
                clarification_question="Which PDFs should I merge?",
            ),
            clarification_question="Which PDFs should I merge?",
        )
    )
    assert "Which PDFs should I merge?" in window._result_view.toPlainText()

    # Execution result formatting
    window._on_execution_finished(
        ExecutionResult(
            success=True,
            intent="list_files",
            operation_type="read",
            summary="Listed 1 file(s).",
            data={"files": [{"relative_path": "a.txt"}]},
        )
    )
    assert "Listed 1 file(s)." in window._result_view.toPlainText()
    assert window._history_panel._table.rowCount() == 1
