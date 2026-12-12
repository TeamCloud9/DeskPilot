"""Deterministic file operation modules and shared execution context."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core.output_manager import OutputManager
from safety.backup_manager import BackupManager
from safety.confirmation import ConfirmationDecision
from safety.path_validator import PathValidator


@dataclass(frozen=True)
class OperationContext:
    """Runtime context passed to deterministic operation handlers."""

    project_root: Path
    path_validator: PathValidator
    output_manager: OutputManager
    backup_manager: BackupManager
    decision: ConfirmationDecision | None = None
