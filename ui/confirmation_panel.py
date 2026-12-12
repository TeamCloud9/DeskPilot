"""Write-operation confirmation panel for DeskPilot."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from safety.confirmation import ConfirmationDecision, ConfirmationRequest, SaveMode


class ConfirmationPanel(QGroupBox):
    """Displays write-operation details, collision warnings, and Approve/Cancel controls."""

    approved = Signal(object)
    cancelled = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Write Operation Confirmation Required", parent)
        self._current_request: ConfirmationRequest | None = None
        self._project_root: Path | None = None

        self.setStyleSheet(
            "QGroupBox { font-weight: 600; border: 1px solid #d97706; border-radius: 6px; "
            "margin-top: 8px; padding-top: 10px; }"
        )

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        self._summary_label = QLabel()
        self._summary_label.setWordWrap(True)
        self._summary_label.setStyleSheet("font-weight: 400;")
        layout.addWidget(self._summary_label)

        self._collision_banner = QLabel()
        self._collision_banner.setWordWrap(True)
        self._collision_banner.setStyleSheet(
            "background-color: #fef3c7; color: #92400e; padding: 6px; border-radius: 4px;"
        )
        self._collision_banner.setVisible(False)
        layout.addWidget(self._collision_banner)

        self._save_group = QButtonGroup(self)
        self._radio_new = QRadioButton("Save as new file (collision-safe auto-suffix, recommended)")
        self._radio_overwrite = QRadioButton(
            "Overwrite existing file (creates automatic backup in .deskpilot_backups/)"
        )
        self._radio_custom = QRadioButton("Rename output target before executing:")
        self._radio_new.setChecked(True)

        self._save_group.addButton(self._radio_new)
        self._save_group.addButton(self._radio_overwrite)
        self._save_group.addButton(self._radio_custom)

        layout.addWidget(self._radio_new)
        layout.addWidget(self._radio_overwrite)

        custom_row = QHBoxLayout()
        custom_row.addWidget(self._radio_custom)
        self._custom_name_input = QLineEdit()
        self._custom_name_input.setPlaceholderText("e.g., custom_output.pdf")
        self._custom_name_input.setEnabled(False)
        custom_row.addWidget(self._custom_name_input, stretch=1)
        layout.addLayout(custom_row)

        self._radio_custom.toggled.connect(self._custom_name_input.setEnabled)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.clicked.connect(self._on_cancel)
        btn_row.addWidget(self._cancel_btn)

        self._approve_btn = QPushButton("Approve & Execute")
        self._approve_btn.setStyleSheet(
            "background-color: #15803d; color: white; font-weight: 600; padding: 6px 14px;"
        )
        self._approve_btn.clicked.connect(self._on_approve)
        btn_row.addWidget(self._approve_btn)
        layout.addLayout(btn_row)

        self.setVisible(False)

    def load_request(self, request: ConfirmationRequest, project_root: Path) -> None:
        """Populate the panel with a pending ConfirmationRequest and show it."""
        self._current_request = request
        self._project_root = project_root

        def _rel(p: Path) -> str:
            try:
                return p.relative_to(project_root).as_posix()
            except ValueError:
                return str(p)

        sources = ", ".join(_rel(p) for p in request.source_files) or "(none)"
        outputs = ", ".join(_rel(p) for p in request.proposed_outputs) or "(auto / in-place)"
        self._summary_label.setText(
            f"<b>Operation:</b> {request.intent} [WRITE] — {request.description}<br>"
            f"<b>Source file(s):</b> {sources}<br>"
            f"<b>Proposed output(s):</b> {outputs}"
        )

        if request.collisions:
            coll_list = ", ".join(_rel(p) for p in request.collisions)
            self._collision_banner.setText(
                f"Warning: Target file(s) already exist ({coll_list}). "
                "Default mode will save with a numbered suffix instead of overwriting."
            )
            self._collision_banner.setVisible(True)
        else:
            self._collision_banner.setVisible(False)

        self._radio_new.setChecked(True)
        self._custom_name_input.clear()
        self.setVisible(True)

    def clear_request(self) -> None:
        """Reset and hide the confirmation panel."""
        self._current_request = None
        self.setVisible(False)

    def _selected_save_mode(self) -> SaveMode:
        if self._radio_overwrite.isChecked():
            return "overwrite_with_backup"
        if self._radio_custom.isChecked():
            return "custom_name"
        return "new_file"

    def _on_approve(self) -> None:
        if self._current_request is None:
            return
        mode = self._selected_save_mode()
        custom_name = self._custom_name_input.text().strip() if mode == "custom_name" else None
        if mode == "custom_name" and not custom_name:
            self._collision_banner.setText("Please enter a custom output filename before approving.")
            self._collision_banner.setVisible(True)
            return

        decision = ConfirmationDecision(
            request_id=self._current_request.request_id,
            approved=True,
            save_mode=mode,
            custom_output_name=custom_name,
        )
        self.setVisible(False)
        self.approved.emit(decision)

    def _on_cancel(self) -> None:
        if self._current_request is None:
            return
        req_id = self._current_request.request_id
        self.clear_request()
        self.cancelled.emit(req_id)
