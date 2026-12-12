"""Pre-write backup management inside the project directory."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import shutil

from config import AppConfig


class BackupError(RuntimeError):
    """Raised when creating a pre-write backup fails."""


class BackupManager:
    """Creates timestamped backups inside a hidden folder within project_root."""

    def __init__(
        self,
        project_root: Path,
        *,
        backup_dir_name: str = AppConfig.backup_dir_name,
    ) -> None:
        self.project_root = project_root.resolve(strict=True)
        self.backup_dir = (self.project_root / backup_dir_name).resolve(strict=False)
        if not self.backup_dir.is_relative_to(self.project_root):
            raise BackupError("Backup directory must remain inside the project root.")

    def create_backup(self, target_path: Path) -> Path:
        """Copy an existing target file into the backup directory before overwriting."""
        resolved_target = target_path.resolve(strict=True)
        if not resolved_target.is_relative_to(self.project_root):
            raise BackupError("Cannot back up a file outside the project directory.")
        if not resolved_target.is_file():
            raise BackupError(f"Backup target is not a file: {resolved_target}")

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        candidate = self.backup_dir / f"{timestamp}_{resolved_target.name}"
        counter = 1
        while candidate.exists():
            candidate = (
                self.backup_dir
                / f"{timestamp}_{counter}_{resolved_target.stem}{resolved_target.suffix}"
            )
            counter += 1

        shutil.copy2(resolved_target, candidate)
        return candidate
