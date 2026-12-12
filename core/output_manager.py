"""Collision-safe output path resolution and execution result container."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from safety.backup_manager import BackupManager, BackupRecord
from safety.confirmation import ConfirmationDecision
from safety.path_validator import PathValidator


@dataclass(frozen=True)
class ExecutionResult:
    """Structured result returned by all deterministic DeskPilot operations."""

    success: bool
    intent: str
    operation_type: Literal["read", "write"]
    summary: str
    data: Any = None
    output_paths: tuple[Path, ...] = ()
    backup_paths: tuple[Path, ...] = ()


class OutputManager:
    """Resolves collision-safe output paths and coordinates pre-write backups."""

    def __init__(
        self,
        path_validator: PathValidator,
        backup_manager: BackupManager,
    ) -> None:
        self.path_validator = path_validator
        self.backup_manager = backup_manager

    @staticmethod
    def resolve_collision_safe_path(target_path: Path) -> Path:
        """Return target_path if free, otherwise stem_1.ext, stem_2.ext, etc."""
        if not target_path.exists():
            return target_path
        stem = target_path.stem
        suffix = target_path.suffix
        parent = target_path.parent
        counter = 1
        while True:
            candidate = parent / f"{stem}_{counter}{suffix}"
            if not candidate.exists():
                return candidate
            counter += 1

    def prepare_output_path(
        self,
        proposed_path: Path,
        decision: ConfirmationDecision,
        *,
        allowed_extensions: frozenset[str] | None = None,
    ) -> tuple[Path, BackupRecord | None]:
        """Resolve final output path and create a backup if overwriting an existing file."""
        target = proposed_path
        if decision.save_mode == "custom_name" and decision.custom_output_name:
            target = self.path_validator.validate_output_path(
                decision.custom_output_name,
                allowed_extensions=allowed_extensions,
            )

        if decision.save_mode == "overwrite_with_backup":
            backup_record: BackupRecord | None = None
            if target.exists() and target.is_file():
                backup_record = self.backup_manager.create_backup(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            return target, backup_record

        safe_target = self.resolve_collision_safe_path(target)
        safe_target.parent.mkdir(parents=True, exist_ok=True)
        return safe_target, None
