"""Pre-write backup management for DeskPilot."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil


@dataclass(frozen=True)
class BackupRecord:
    """Metadata describing a pre-write backup snapshot."""

    original_path: Path
    backup_path: Path
    timestamp: str


class BackupManager:
    """Creates timestamped backups inside <project_root>/.deskpilot_backups/."""

    def __init__(
        self,
        project_root: Path,
        *,
        backup_dir_name: str = ".deskpilot_backups",
    ) -> None:
        self.project_root = Path(project_root).resolve(strict=True)
        self.backup_dir = self.project_root / backup_dir_name

    def _ensure_backup_dir(self) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        return self.backup_dir

    def create_backup(self, target_path: Path) -> BackupRecord:
        """Copy an existing file inside project_root into .deskpilot_backups/ before overwrite."""
        resolved = Path(target_path).resolve(strict=True)
        if not resolved.is_relative_to(self.project_root):
            raise ValueError(f"Cannot back up file outside workspace: {target_path}")
        if not resolved.is_file():
            raise FileNotFoundError(f"Cannot back up missing file: {target_path}")

        backup_root = self._ensure_backup_dir()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        rel = resolved.relative_to(self.project_root)
        safe_name = "__".join(rel.parts)
        backup_path = backup_root / f"{stamp}_{safe_name}"
        shutil.copy2(resolved, backup_path)
        return BackupRecord(
            original_path=resolved,
            backup_path=backup_path,
            timestamp=stamp,
        )

    def write_manifest(self, operation: str, entries: list[dict[str, str]]) -> Path:
        """Write a JSON manifest recording batch rename/move operations for rollback visibility."""
        backup_root = self._ensure_backup_dir()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        manifest_path = backup_root / f"{stamp}_{operation}_manifest.json"
        payload = {
            "operation": operation,
            "timestamp_utc": stamp,
            "entries": entries,
        }
        manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return manifest_path
