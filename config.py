"""Central configuration for DeskPilot.

Uses only the Python standard library so configuration and startup diagnostics
can load even before third-party packages are installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from urllib.parse import urlparse


ALLOWED_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

# Mapping of PyPI package name -> top-level import name.
REQUIRED_PACKAGES: dict[str, str] = {
    "PySide6": "PySide6",
    "pydantic": "pydantic",
    "httpx": "httpx",
    "python-docx": "docx",
    "openpyxl": "openpyxl",
    "pypdf": "pypdf",
    "Pillow": "PIL",
    "pytest": "pytest",
}

DEFAULT_SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".docx",
        ".xlsx",
        ".pdf",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".bmp",
        ".tiff",
    }
)

PROTECTED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".deskpilot_backups",
    }
)


def validate_local_ollama_url(url: str) -> str:
    """Validate that the configured Ollama URL points strictly to localhost.

    Raises:
        ValueError: If the URL scheme or host is not a local loopback endpoint.
    """
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(
            f"Unsupported Ollama URL scheme {parsed.scheme!r}; expected 'http' or 'https'."
        )
    hostname = (parsed.hostname or "").lower()
    if hostname not in ALLOWED_LOCAL_HOSTS:
        raise ValueError(
            f"External Ollama host {hostname!r} is not allowed. "
            "DeskPilot requires a local loopback host (localhost, 127.0.0.1, or ::1)."
        )
    if parsed.username or parsed.password:
        raise ValueError("Ollama URL must not contain embedded credentials.")
    return cleaned


def _parse_timeout(raw_value: str | None, default: float = 30.0) -> float:
    """Parse a positive timeout value from environment configuration."""
    if not raw_value:
        return default
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(f"Invalid DESKPILOT_OLLAMA_TIMEOUT value: {raw_value!r}") from exc
    if value <= 0:
        raise ValueError("DESKPILOT_OLLAMA_TIMEOUT must be greater than 0.")
    return value


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration for DeskPilot."""

    app_name: str = "DeskPilot"
    version: str = "0.2.0-phase2"
    base_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent)
    workspace_dir: Path = field(init=False)
    logs_dir: Path = field(init=False)
    log_file: Path = field(init=False)
    history_file: Path = field(init=False)

    ollama_base_url: str = field(
        default_factory=lambda: os.getenv("DESKPILOT_OLLAMA_URL", "http://localhost:11434")
    )
    ollama_model: str = field(
        default_factory=lambda: os.getenv("DESKPILOT_OLLAMA_MODEL", "qwen2.5:3b")
    )
    ollama_timeout_seconds: float = field(
        default_factory=lambda: _parse_timeout(os.getenv("DESKPILOT_OLLAMA_TIMEOUT"), 30.0)
    )

    log_level: str = field(default_factory=lambda: os.getenv("DESKPILOT_LOG_LEVEL", "INFO"))
    log_max_bytes: int = 5 * 1024 * 1024
    log_backup_count: int = 3

    max_scanned_files: int = 500
    backup_dir_name: str = ".deskpilot_backups"
    supported_extensions: frozenset[str] = DEFAULT_SUPPORTED_EXTENSIONS
    protected_dir_names: frozenset[str] = PROTECTED_DIR_NAMES

    def __post_init__(self) -> None:
        resolved_base = self.base_dir.resolve()
        object.__setattr__(self, "base_dir", resolved_base)
        object.__setattr__(self, "workspace_dir", resolved_base / "workspace")
        object.__setattr__(self, "logs_dir", resolved_base / "logs")
        object.__setattr__(self, "log_file", resolved_base / "logs" / "deskpilot.log")
        object.__setattr__(self, "history_file", resolved_base / "logs" / "history.jsonl")
        object.__setattr__(
            self, "ollama_base_url", validate_local_ollama_url(self.ollama_base_url)
        )

        cleaned_model = self.ollama_model.strip()
        if not cleaned_model:
            raise ValueError("OLLAMA_MODEL must not be empty.")
        object.__setattr__(self, "ollama_model", cleaned_model)

    def ensure_directories(self) -> None:
        """Create required runtime directories if they do not exist."""
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


def load_config() -> AppConfig:
    """Load and validate DeskPilot configuration."""
    return AppConfig()
