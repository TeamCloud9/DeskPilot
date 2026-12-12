"""Collision-safe output path resolution for DeskPilot write operations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal

from safety.backup_manager import BackupManager
from safety.path_validator import PathValidator


SaveMode = Literal["collision_safe", "overwrite", "custom"]


@dataclass(frozen=True)
class OutputTargetPreview:
    """Preview of proposed and collision-safe output paths before confirmation."""

    proposed_path: Path
    collision_safe_path: Path
    exists: bool


def make_collision_safe_path(target_path: Path) -> Path:
    """Return target_path if unused, otherwise append an incremental numeric suffix."""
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


class OutputManager:
    """Resolves safe output destinations and coordinates pre-overwrite backups."""

    def __init__(
        self,
        path_validator: PathValidator,
        backup_manager: BackupManager,
    ) -> None:
        self.path_validator = path_validator
        self.backup_manager = backup_manager

    def preview_target(
        self,
        raw_filename: str,
        *,
        expected_extensions: Iterable[str] | None = None,
    ) -> OutputTargetPreview:
        """Validate a proposed output filename and detect whether it collides."""
        proposed = self.path_validator.validate_output_filename(
            raw_filename,
            expected_extensions=expected_extensions,
        )
        return OutputTargetPreview(
            proposed_path=proposed,
            collision_safe_path=make_collision_safe_path(proposed),
            exists=proposed.exists(),
        )

    def resolve_final_target(
        self,
        proposed_path: Path,
        *,
        save_mode: SaveMode = "collision_safe",
        custom_filename: str | None = None,
        expected_extensions: Iterable[str] | None = None,
    ) -> tuple[Path, Path | None]:
        """Resolve the final destination path after user confirmation.

        Returns:
            (final_output_path, backup_path_if_created)
        """
        target = proposed_path
        if save_mode == "custom":
            if not custom_filename or not custom_filename.strip():
                raise ValueError("custom_filename is required when save_mode is 'custom'.")
            target = self.path_validator.validate_output_filename(
                custom_filename,
                expected_extensions=expected_extensions,
            )

        backup_path: Path | None = None
        if target.exists():
            if save_mode == "overwrite":
                backup_path = self.backup_manager.create_backup(target)
            else:
                target = make_collision_safe_path(target)

        target.parent.mkdir(parents=True, exist_ok=True)
        return target, backup_path
