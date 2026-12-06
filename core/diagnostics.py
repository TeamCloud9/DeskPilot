"""Startup dependency and local Ollama diagnostics for DeskPilot.

Implemented using only the Python standard library so diagnostics run cleanly
even when third-party packages are missing.
"""

from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Literal
import urllib.error
import urllib.request

from config import AppConfig, REQUIRED_PACKAGES
from core.llm_client import matches_model_name


DiagnosticStatus = Literal["PASS", "WARN", "FAIL"]


@dataclass(frozen=True)
class DiagnosticCheck:
    """Single startup diagnostic check outcome."""

    name: str
    status: DiagnosticStatus
    summary: str
    remediation: str | None = None


@dataclass(frozen=True)
class DiagnosticReport:
    """Aggregated startup diagnostic report."""

    checks: tuple[DiagnosticCheck, ...]
    missing_packages: tuple[str, ...]
    available_models: tuple[str, ...]

    @property
    def has_failures(self) -> bool:
        return any(item.status == "FAIL" for item in self.checks)

    @property
    def is_ready(self) -> bool:
        return not self.has_failures

    def format_report(self) -> str:
        """Render a clear human-readable terminal diagnostic summary."""
        lines = ["DeskPilot Startup Diagnostics", "=" * 31]
        for item in self.checks:
            lines.append(f"[{item.status}] {item.name}: {item.summary}")
            if item.remediation:
                lines.append(f"       Fix: {item.remediation}")
        lines.append("=" * 31)
        overall = "READY" if self.is_ready else "ACTION REQUIRED"
        lines.append(f"Overall Status: {overall}")
        return "\n".join(lines)


def check_python_version() -> DiagnosticCheck:
    """Verify Python 3.11+ is active."""
    major, minor, micro = sys.version_info[:3]
    version_str = f"{major}.{minor}.{micro}"
    if (major, minor) < (3, 11):
        return DiagnosticCheck(
            name="Python Version",
            status="FAIL",
            summary=f"Found Python {version_str}; DeskPilot requires Python 3.11 or newer.",
            remediation="Install Python 3.11 or 3.12 (Windows 10: winget install Python.Python.3.12).",
        )
    if (major, minor) >= (3, 14):
        return DiagnosticCheck(
            name="Python Version",
            status="WARN",
            summary=(
                f"Found Python {version_str}. Supported (3.11+), though Python 3.11 or 3.12 "
                "is recommended for prebuilt PySide6 wheels on Windows 10."
            ),
        )
    return DiagnosticCheck(
        name="Python Version",
        status="PASS",
        summary=f"Python {version_str} detected.",
    )


def check_python_packages(
    packages: dict[str, str] | None = None,
) -> tuple[DiagnosticCheck, tuple[str, ...]]:
    """Check whether required third-party Python packages are importable."""
    package_map = packages if packages is not None else REQUIRED_PACKAGES
    missing: list[str] = []
    for pypi_name, import_name in package_map.items():
        if importlib.util.find_spec(import_name) is None:
            missing.append(pypi_name)

    if missing:
        return (
            DiagnosticCheck(
                name="Python Packages",
                status="FAIL",
                summary=f"Missing {len(missing)} package(s): {', '.join(missing)}.",
                remediation="Activate your .venv and run: pip install -r requirements.txt",
            ),
            tuple(missing),
        )

    return (
        DiagnosticCheck(
            name="Python Packages",
            status="PASS",
            summary=f"All {len(package_map)} required Python packages are installed.",
        ),
        (),
    )


def find_ollama_executable() -> str | None:
    """Locate the Ollama executable on PATH or standard OS install locations."""
    on_path = shutil.which("ollama")
    if on_path:
        return on_path

    candidates: list[Path] = []
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe")
    if sys.platform == "darwin":
        candidates.append(Path("/Applications/Ollama.app"))

    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def check_ollama_installation() -> DiagnosticCheck:
    """Verify whether Ollama is installed locally on the machine."""
    executable = find_ollama_executable()
    if executable:
        return DiagnosticCheck(
            name="Ollama Installation",
            status="PASS",
            summary=f"Ollama found at {executable}.",
        )
    return DiagnosticCheck(
        name="Ollama Installation",
        status="FAIL",
        summary="Ollama executable was not found on PATH or standard install locations.",
        remediation=(
            "Install Ollama for Windows 10 (winget install Ollama.Ollama or "
            "https://ollama.com/download/windows), then reopen your terminal."
        ),
    )


def query_ollama_models(base_url: str, timeout_seconds: float = 3.0) -> list[str]:
    """Query the local Ollama /api/tags endpoint using stdlib urllib."""
    endpoint = f"{base_url.rstrip('/')}/api/tags"
    request = urllib.request.Request(endpoint, method="GET")
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        raw = response.read().decode("utf-8")
    payload = json.loads(raw)
    models: list[str] = []
    for entry in payload.get("models", []):
        name = entry.get("name")
        if isinstance(name, str) and name.strip():
            models.append(name.strip())
    return models


def check_ollama_server_and_model(
    config: AppConfig,
) -> tuple[DiagnosticCheck, DiagnosticCheck, tuple[str, ...]]:
    """Verify local Ollama server reachability and configured model availability."""
    try:
        models = query_ollama_models(
            config.ollama_base_url,
            timeout_seconds=min(config.ollama_timeout_seconds, 5.0),
        )
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        server_check = DiagnosticCheck(
            name="Ollama Local API",
            status="FAIL",
            summary=f"Local Ollama server is unreachable at {config.ollama_base_url} ({exc}).",
            remediation="Start the Ollama desktop app or run: ollama serve",
        )
        model_check = DiagnosticCheck(
            name="Configured Model",
            status="FAIL",
            summary=f"Cannot verify model '{config.ollama_model}' while Ollama server is offline.",
            remediation=f"After starting Ollama, run: ollama pull {config.ollama_model}",
        )
        return server_check, model_check, ()

    server_check = DiagnosticCheck(
        name="Ollama Local API",
        status="PASS",
        summary=f"Reachable at {config.ollama_base_url} ({len(models)} model(s) installed).",
    )

    if matches_model_name(config.ollama_model, models):
        model_check = DiagnosticCheck(
            name="Configured Model",
            status="PASS",
            summary=f"Model '{config.ollama_model}' is available locally.",
        )
    else:
        installed_hint = f" Installed: {', '.join(models)}." if models else " No models installed."
        model_check = DiagnosticCheck(
            name="Configured Model",
            status="FAIL",
            summary=f"Model '{config.ollama_model}' is not available.{installed_hint}",
            remediation=f"Pull the model locally with: ollama pull {config.ollama_model}",
        )

    return server_check, model_check, tuple(models)


def run_startup_diagnostics(config: AppConfig) -> DiagnosticReport:
    """Execute all Phase 2 environment, dependency, and Ollama startup checks."""
    py_check = check_python_version()
    pkg_check, missing_pkgs = check_python_packages()
    ollama_bin_check = check_ollama_installation()
    server_check, model_check, models = check_ollama_server_and_model(config)

    return DiagnosticReport(
        checks=(py_check, pkg_check, ollama_bin_check, server_check, model_check),
        missing_packages=missing_pkgs,
        available_models=models,
    )
