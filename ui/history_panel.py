"""Execution history panel for DeskPilot."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget


class HistoryPanel(QWidget):
    """Displays chronological DeskPilot operation history."""

    def __init__(self, history_file: Path | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._history_file = history_file

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(
            ["Time (UTC)", "Intent", "Type", "Status", "Summary"]
        )
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self._table)

        if self._history_file is not None:
            self.load_from_jsonl(self._history_file)

    def add_entry(
        self,
        *,
        timestamp: str,
        intent: str,
        operation_type: str,
        success: bool,
        summary: str,
    ) -> None:
        """Insert a new execution record at the top of the table."""
        self._table.insertRow(0)
        values = [
            timestamp[:19].replace("T", " "),
            intent,
            operation_type.upper(),
            "PASS" if success else "FAIL",
            summary,
        ]
        for col, text in enumerate(values):
            self._table.setItem(0, col, QTableWidgetItem(text))

    def load_from_jsonl(self, history_file: Path) -> None:
        """Populate history rows from an existing logs/history.jsonl file."""
        self._table.setRowCount(0)
        if not history_file.exists():
            return
        try:
            lines = history_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        for raw in lines[-100:]:
            if not raw.strip():
                continue
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            self.add_entry(
                timestamp=str(entry.get("timestamp_utc", "")),
                intent=str(entry.get("intent", "")),
                operation_type=str(entry.get("operation_type", "")),
                success=bool(entry.get("success", False)),
                summary=str(entry.get("summary", "")),
            )
