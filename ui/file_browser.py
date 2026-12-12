"""Workspace file browser widget for DeskPilot."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import PROTECTED_DIR_NAMES
from core.file_scanner import FileScanner


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


class FileBrowserWidget(QWidget):
    """Displays files inside the selected project workspace."""

    file_selected = Signal(str)

    def __init__(self, project_root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._project_root = Path(project_root)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("Workspace Files")
        title.setStyleSheet("font-weight: 600;")
        header.addWidget(title)
        header.addStretch(1)

        self._count_label = QLabel("0 files")
        self._count_label.setStyleSheet("color: #666;")
        header.addWidget(self._count_label)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(lambda: self.refresh(self._project_root))
        header.addWidget(refresh_btn)
        layout.addLayout(header)

        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(["File", "Type", "Size"])
        self._tree.setRootIsDecorated(False)
        self._tree.setAlternatingRowColors(True)
        self._tree.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self._tree, stretch=1)

        self.refresh(self._project_root)

    def _on_item_clicked(self, item: QTreeWidgetItem) -> None:
        rel_path = item.data(0, Qt.UserRole)
        if isinstance(rel_path, str):
            self.file_selected.emit(rel_path)

    def refresh(self, project_root: Path | None = None) -> None:
        """Re-scan project_root and populate the tree."""
        if project_root is not None:
            self._project_root = Path(project_root)

        self._tree.clear()
        if not self._project_root.exists() or not self._project_root.is_dir():
            self._count_label.setText("0 files")
            return

        scanner = FileScanner(
            self._project_root,
            protected_dir_names=PROTECTED_DIR_NAMES,
        )
        entries = scanner.scan(filter_supported=False)
        for meta in entries:
            item = QTreeWidgetItem(
                [
                    meta.relative_path,
                    meta.extension or "(none)",
                    _format_size(meta.size_bytes),
                ]
            )
            item.setData(0, Qt.UserRole, meta.relative_path)
            self._tree.addTopLevelItem(item)

        self._tree.resizeColumnToContents(1)
        self._tree.resizeColumnToContents(2)
        self._count_label.setText(f"{len(entries)} file(s)")
