"""Directory sandboxing and path validation for DeskPilot."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Iterable

from config import PROTECTED_DIR_NAMES


_SHELL_META_CHARS = frozenset({";", "|", "&", "`", "$", "\x00"})
_DRIVE_OR_UNC_RE = re.compile(r"^([A-Za-z]:|\\\\|//)")


class PathValidationError(ValueError):
    """Raised when a path escapes the project root, targets protected dirs, or is invalid."""


class PathValidator:
    """Enforces canonical directory sandboxing inside a user-selected project root."""

    def __init__(
        self,
        project_root: Path,
        *,
        protected_dir_names: frozenset[str] = PROTECTED_DIR_NAMES,
    ) -> None:
        resolved_root = Path(project_root).resolve(strict=True)
        if not resolved_root.is_dir():
            raise PathValidationError(f"Project root is not a directory: {project_root}")
        self.project_root: Path = resolved_root
        self.protected_dir_names: frozenset[str] = frozenset(
            name.lower() for name in protected_dir_names
        )

    def _check_raw_string(self, raw_path: str) -> str:
        """Validate raw path string before filesystem resolution."""
        if not isinstance(raw_path, str):
            raise PathValidationError("Path must be a string.")
        cleaned = raw_path.strip()
        if not cleaned:
            raise PathValidationError("Path must not be empty.")
        if any(ord(ch) < 32 for ch in cleaned) or any(ch in _SHELL_META_CHARS for ch in cleaned):
            raise PathValidationError(f"Unsafe or control characters in path: {raw_path!r}")
        if cleaned.startswith(("/", "\\")) or _DRIVE_OR_UNC_RE.match(cleaned):
            raise PathValidationError(
                f"Absolute paths are not allowed; use a relative path inside the workspace: {raw_path!r}"
            )
        parts = [part for part in re.split(r"[\\/]+", cleaned) if part]
        if ".." in parts:
            raise PathValidationError(f"Path traversal ('..') is not allowed: {raw_path!r}")
        for part in parts:
            if part.lower() in self.protected_dir_names:
                raise PathValidationError(
                    f"Access to protected directory '{part}' is not allowed."
                )
        return cleaned

    def _ensure_within_root(self, candidate: Path, *, original: str) -> Path:
        """Verify a resolved path stays strictly inside project_root and protected rules."""
        if not candidate.is_relative_to(self.project_root):
            raise PathValidationError(
                f"Path {original!r} resolves outside the workspace root."
            )
        rel_parts = candidate.relative_to(self.project_root).parts
        for part in rel_parts:
            if part.lower() in self.protected_dir_names:
                raise PathValidationError(
                    f"Resolved path targets protected directory '{part}'."
                )
        return candidate

    def resolve_relative(self, raw_path: str, *, must_exist: bool = False) -> Path:
        """Resolve a relative path canonically inside project_root."""
        cleaned = self._check_raw_string(raw_path)
        joined = self.project_root / cleaned
        try:
            resolved = joined.resolve(strict=must_exist)
        except OSError as exc:
            raise PathValidationError(
                f"Could not resolve path {raw_path!r} inside workspace: {exc}"
            ) from exc
        return self._ensure_within_root(resolved, original=raw_path)

    def validate_input_file(
        self,
        raw_path: str,
        *,
        allowed_extensions: Iterable[str] | None = None,
    ) -> Path:
        """Validate an existing input file inside project_root."""
        resolved = self.resolve_relative(raw_path, must_exist=True)
        if not resolved.is_file():
            raise PathValidationError(f"Expected a file, but found a directory: {raw_path!r}")
        if allowed_extensions is not None:
            allowed = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in allowed_extensions}
            if resolved.suffix.lower() not in allowed:
                raise PathValidationError(
                    f"Unsupported file extension {resolved.suffix!r} for {raw_path!r}; "
                    f"expected one of {sorted(allowed)}."
                )
        return resolved

    def validate_output_path(
        self,
        raw_path: str,
        *,
        allowed_extensions: Iterable[str] | None = None,
    ) -> Path:
        """Validate a target output file path inside project_root (need not exist yet)."""
        resolved = self.resolve_relative(raw_path, must_exist=False)
        if resolved == self.project_root:
            raise PathValidationError("Output path cannot be the workspace root directory.")
        if resolved.exists() and resolved.is_dir():
            raise PathValidationError(f"Output path points to an existing directory: {raw_path!r}")
        if allowed_extensions is not None:
            allowed = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in allowed_extensions}
            if resolved.suffix.lower() not in allowed:
                raise PathValidationError(
                    f"Unsupported output extension {resolved.suffix!r} for {raw_path!r}; "
                    f"expected one of {sorted(allowed)}."
                )
        return resolved

    def validate_directory(
        self,
        raw_path: str = "",
        *,
        must_exist: bool = True,
    ) -> Path:
        """Validate a workspace directory (empty string resolves to project_root)."""
        if not raw_path.strip():
            return self.project_root
        resolved = self.resolve_relative(raw_path, must_exist=must_exist)
        if must_exist and not resolved.is_dir():
            raise PathValidationError(f"Expected a directory at {raw_path!r}.")
        if resolved.exists() and not resolved.is_dir():
            raise PathValidationError(f"Path exists and is not a directory: {raw_path!r}")
        return resolved
