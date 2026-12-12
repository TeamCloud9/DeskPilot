"""Directory sandboxing and path containment validation for DeskPilot."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Iterable

from config import PROTECTED_DIR_NAMES


_SHELL_META_CHARS = frozenset({";", "|", "&", "`", "$", "\x00"})
_INVALID_WINDOWS_CHARS = frozenset({'<', '>', ':', '"', '|', '?', '*'})
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_DANGEROUS_OUTPUT_EXTENSIONS = frozenset(
    {".exe", ".bat", ".cmd", ".ps1", ".sh", ".vbs", ".js", ".py", ".dll", ".msi", ".com"}
)


class PathValidationError(ValueError):
    """Raised when a path fails existence, extension, or filename checks."""


class PathSecurityError(PathValidationError):
    """Raised when a path violates sandboxing, containment, or safety rules."""


class PathValidator:
    """Validates and resolves all file/directory paths inside a selected project root."""

    def __init__(
        self,
        project_root: Path | str,
        *,
        protected_dirs: frozenset[str] = PROTECTED_DIR_NAMES,
    ) -> None:
        try:
            root = Path(project_root).resolve(strict=True)
        except OSError as exc:
            raise PathValidationError(
                f"Project directory does not exist or is inaccessible: {project_root!r}"
            ) from exc
        if not root.is_dir():
            raise PathValidationError(f"Project root is not a directory: {root}")
        self.project_root = root
        self.protected_dirs = frozenset(name.lower() for name in protected_dirs)

    def _validate_relative_text(self, raw_path: str, *, allow_empty: bool = False) -> str:
        if not isinstance(raw_path, str):
            raise PathValidationError("Path must be a string.")
        stripped = raw_path.strip()
        if not stripped:
            if allow_empty:
                return ""
            raise PathValidationError("Path must not be empty.")
        if any(ord(ch) < 32 for ch in stripped):
            raise PathSecurityError(f"Control characters are not allowed in path {raw_path!r}.")
        if any(ch in _SHELL_META_CHARS for ch in stripped):
            raise PathSecurityError(f"Unsafe characters detected in path {raw_path!r}.")
        if stripped.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", stripped):
            raise PathSecurityError(
                f"Absolute paths are not allowed outside project directory: {raw_path!r}."
            )

        parts = [part for part in re.split(r"[\\/]+", stripped) if part != ""]
        for part in parts:
            if part == "..":
                raise PathSecurityError(
                    f"Path traversal ('..') is not allowed in path {raw_path!r}."
                )
            if part.lower() in self.protected_dirs:
                raise PathSecurityError(
                    f"Access to protected directory {part!r} is not allowed."
                )
            if any(ch in _INVALID_WINDOWS_CHARS for ch in part):
                raise PathSecurityError(
                    f"Invalid filename characters in path segment {part!r}."
                )
            if part.endswith((" ", ".")) and part != ".":
                raise PathSecurityError(
                    f"Path segment {part!r} cannot end with a space or period."
                )
            stem = part.split(".", 1)[0].upper()
            if stem in _WINDOWS_RESERVED_NAMES:
                raise PathSecurityError(
                    f"Reserved system name {part!r} is not allowed in path."
                )
        return stripped

    def _resolve_contained(self, relative_path: str, *, must_exist: bool) -> Path:
        if not relative_path:
            return self.project_root
        candidate = (self.project_root / Path(*re.split(r"[\\/]+", relative_path))).resolve(
            strict=must_exist
        )
        if not candidate.is_relative_to(self.project_root):
            raise PathSecurityError(
                f"Path {relative_path!r} escapes the project directory {self.project_root}."
            )
        # Re-check resolved path segments for protected directories (e.g., symlink into .git).
        rel_resolved = candidate.relative_to(self.project_root)
        for part in rel_resolved.parts:
            if part.lower() in self.protected_dirs:
                raise PathSecurityError(
                    f"Resolved path enters protected directory {part!r}."
                )
        return candidate

    def validate_input_file(
        self,
        raw_path: str,
        *,
        allowed_extensions: Iterable[str] | None = None,
        must_exist: bool = True,
    ) -> Path:
        """Validate an input file path for containment, existence, type, and extension."""
        cleaned = self._validate_relative_text(raw_path, allow_empty=False)
        try:
            resolved = self._resolve_contained(cleaned, must_exist=must_exist)
        except FileNotFoundError as exc:
            raise PathValidationError(f"Input file not found: {raw_path!r}.") from exc
        except OSError as exc:
            raise PathValidationError(f"Invalid input file path {raw_path!r}: {exc}") from exc

        if must_exist and not resolved.is_file():
            raise PathValidationError(f"Expected a file, but found a directory: {raw_path!r}.")

        if allowed_extensions is not None:
            normalized_exts = {ext.lower() for ext in allowed_extensions}
            suffix = resolved.suffix.lower()
            if suffix not in normalized_exts:
                allowed_str = ", ".join(sorted(normalized_exts))
                raise PathValidationError(
                    f"Unsupported file extension {suffix or '(none)'!r} for {raw_path!r}. "
                    f"Allowed: {allowed_str}."
                )
        return resolved

    def validate_subpath(
        self,
        raw_path: str,
        *,
        must_exist: bool = True,
        expect_dir: bool = True,
    ) -> Path:
        """Validate an optional subdirectory or file path inside the project root."""
        cleaned = self._validate_relative_text(raw_path, allow_empty=True)
        try:
            resolved = self._resolve_contained(cleaned, must_exist=must_exist)
        except FileNotFoundError as exc:
            raise PathValidationError(f"Directory not found: {raw_path!r}.") from exc
        except OSError as exc:
            raise PathValidationError(f"Invalid directory path {raw_path!r}: {exc}") from exc

        if must_exist and expect_dir and not resolved.is_dir():
            raise PathValidationError(f"Expected a directory at {raw_path!r}.")
        return resolved

    def validate_output_filename(
        self,
        raw_filename: str,
        *,
        expected_extensions: Iterable[str] | None = None,
    ) -> Path:
        """Validate an output filename/relative path inside the project root."""
        cleaned = self._validate_relative_text(raw_filename, allow_empty=False)
        try:
            resolved = self._resolve_contained(cleaned, must_exist=False)
        except OSError as exc:
            raise PathValidationError(f"Invalid output path {raw_filename!r}: {exc}") from exc

        if resolved == self.project_root:
            raise PathValidationError("Output filename cannot be the project root directory.")
        if resolved.exists() and resolved.is_dir():
            raise PathValidationError(
                f"Output filename {raw_filename!r} points to an existing directory."
            )

        suffix = resolved.suffix.lower()
        if suffix in _DANGEROUS_OUTPUT_EXTENSIONS:
            raise PathValidationError(
                f"Output extension {suffix!r} is disallowed for safety reasons."
            )

        if expected_extensions is not None:
            normalized_exts = {ext.lower() for ext in expected_extensions}
            if suffix not in normalized_exts:
                allowed_str = ", ".join(sorted(normalized_exts))
                raise PathValidationError(
                    f"Output filename {raw_filename!r} must use extension: {allowed_str}."
                )
        elif not suffix:
            raise PathValidationError(
                f"Output filename {raw_filename!r} must include a file extension."
            )

        if not resolved.stem or resolved.stem in {".", ".."}:
            raise PathValidationError(f"Invalid output filename {raw_filename!r}.")
        return resolved

    def to_relative(self, path: Path) -> str:
        """Return a normalized POSIX-style relative path inside project_root."""
        resolved = path.resolve(strict=False)
        if not resolved.is_relative_to(self.project_root):
            raise PathValidationError(
                f"Path {path} is outside project directory {self.project_root}."
            )
        return resolved.relative_to(self.project_root).as_posix()
