"""Bounded workspace file scanner for DeskPilot.

Collects lightweight file metadata (never raw file contents) while skipping
protected internal directories and respecting configured scan limits.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from config import AppConfig, PROTECTED_DIR_NAMES
from core.intent_parser import FileMetadata


class FileScanner:
    """Scans a project root directory and returns bounded FileMetadata entries."""

    def __init__(
        self,
        project_root: Path,
        *,
        max_scanned_files: int = 500,
        protected_dir_names: frozenset[str] = PROTECTED_DIR_NAMES,
        supported_extensions: frozenset[str] | None = None,
    ) -> None:
        self.project_root = Path(project_root).resolve(strict=True)
        self.max_scanned_files = max_scanned_files
        self.protected_dir_names = frozenset(name.lower() for name in protected_dir_names)
        self.supported_extensions = (
            frozenset(ext.lower() for ext in supported_extensions)
            if supported_extensions is not None
            else None
        )

    @classmethod
    def from_config(cls, project_root: Path, config: AppConfig) -> FileScanner:
        """Construct a FileScanner using settings from AppConfig."""
        return cls(
            project_root=project_root,
            max_scanned_files=config.max_scanned_files,
            protected_dir_names=config.protected_dir_names,
            supported_extensions=None,
        )

    def scan(self, *, filter_supported: bool = False) -> list[FileMetadata]:
        """Walk project_root and return up to max_scanned_files FileMetadata items."""
        results: list[FileMetadata] = []
        queue: list[Path] = [self.project_root]

        while queue and len(results) < self.max_scanned_files:
            current_dir = queue.pop(0)
            try:
                entries = sorted(current_dir.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            except OSError:
                continue

            for entry in entries:
                if entry.name.lower() in self.protected_dir_names:
                    continue
                if entry.is_symlink():
                    try:
                        resolved = entry.resolve(strict=True)
                    except OSError:
                        continue
                    if not resolved.is_relative_to(self.project_root):
                        continue
                if entry.is_dir():
                    queue.append(entry)
                    continue
                if not entry.is_file():
                    continue

                ext = entry.suffix.lower()
                if filter_supported and self.supported_extensions is not None:
                    if ext not in self.supported_extensions:
                        continue

                try:
                    stat = entry.stat()
                except OSError:
                    continue

                rel = entry.relative_to(self.project_root).as_posix()
                mod_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                results.append(
                    FileMetadata(
                        relative_path=rel,
                        extension=ext,
                        size_bytes=stat.st_size,
                        modified_at=mod_iso,
                    )
                )
                if len(results) >= self.max_scanned_files:
                    break

        return results
