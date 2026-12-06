"""Tests for Phase 2 environment setup, config, logging, Ollama client, and diagnostics."""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace
import urllib.error

import pytest

from config import AppConfig, load_config, validate_local_ollama_url
from core import diagnostics
from core.llm_client import OllamaClient, matches_model_name
from core.logger import get_logger, setup_logging
import main as app_main


def test_validate_local_ollama_url_allows_loopback_hosts() -> None:
    assert validate_local_ollama_url("http://localhost:11434/") == "http://localhost:11434"
    assert validate_local_ollama_url("http://127.0.0.1:11434") == "http://127.0.0.1:11434"
    assert validate_local_ollama_url("http://[::1]:11434") == "http://[::1]:11434"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://api.openai.com/v1",
        "http://192.168.1.50:11434",
        "ftp://localhost:11434",
        "http://user:secret@localhost:11434",
        "not-a-url",
    ],
)
def test_validate_local_ollama_url_rejects_external_or_invalid_urls(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_local_ollama_url(bad_url)


def test_load_config_respects_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESKPILOT_OLLAMA_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("DESKPILOT_OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("DESKPILOT_OLLAMA_TIMEOUT", "45")

    cfg = load_config()
    assert cfg.ollama_base_url == "http://127.0.0.1:11435"
    assert cfg.ollama_model == "llama3.2:3b"
    assert cfg.ollama_timeout_seconds == 45.0


def test_setup_logging_creates_utf8_log_without_duplicate_handlers(tmp_path: Path) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    logger_a = setup_logging(cfg, console=False)
    logger_b = setup_logging(cfg, console=False)

    assert logger_a is logger_b
    assert len(logger_b.handlers) == 1

    child = get_logger("test_setup")
    child.info("DeskPilot phase 2 logging check — UTF-8 OK")
    for handler in logger_b.handlers:
        handler.flush()

    log_text = cfg.log_file.read_text(encoding="utf-8")
    assert "DeskPilot phase 2 logging check — UTF-8 OK" in log_text

    # Clean up file handler before pytest removes tmp_path on Windows.
    for handler in list(logger_b.handlers):
        logger_b.removeHandler(handler)
        handler.close()


def test_matches_model_name_handles_latest_tag() -> None:
    assert matches_model_name("qwen2.5:3b", ["qwen2.5:3b", "llama3.2:1b"])
    assert matches_model_name("qwen2.5", ["qwen2.5:latest"])
    assert matches_model_name("qwen2.5:latest", ["qwen2.5"])
    assert not matches_model_name("qwen2.5:7b", ["qwen2.5:3b"])


def test_ollama_client_rejects_non_local_url(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        AppConfig(base_dir=tmp_path, ollama_base_url="https://example.com")


def test_diagnostics_reports_missing_packages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        diagnostics.importlib.util,
        "find_spec",
        lambda name: None if name in {"PySide6", "docx"} else object(),
    )
    check, missing = diagnostics.check_python_packages(
        {"PySide6": "PySide6", "python-docx": "docx", "pydantic": "pydantic"}
    )
    assert check.status == "FAIL"
    assert missing == ("PySide6", "python-docx")
    assert check.remediation is not None and "requirements.txt" in check.remediation


def test_diagnostics_reports_missing_ollama_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(diagnostics, "find_ollama_executable", lambda: None)
    check = diagnostics.check_ollama_installation()
    assert check.status == "FAIL"
    assert check.remediation is not None and "Ollama" in check.remediation


def test_diagnostics_reports_offline_ollama_and_missing_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path, ollama_model="qwen2.5:3b")

    def raise_offline(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(diagnostics, "query_ollama_models", raise_offline)
    server_check, model_check, models = diagnostics.check_ollama_server_and_model(cfg)
    assert server_check.status == "FAIL"
    assert model_check.status == "FAIL"
    assert models == ()

    monkeypatch.setattr(diagnostics, "query_ollama_models", lambda *a, **kw: ["llama3.2:1b"])
    server_check, model_check, models = diagnostics.check_ollama_server_and_model(cfg)
    assert server_check.status == "PASS"
    assert model_check.status == "FAIL"
    assert "ollama pull qwen2.5:3b" in (model_check.remediation or "")
    assert models == ("llama3.2:1b",)


def test_main_cli_starts_and_writes_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    monkeypatch.setattr(app_main, "load_config", lambda: cfg)
    monkeypatch.setattr(
        app_main,
        "run_startup_diagnostics",
        lambda c: diagnostics.DiagnosticReport(
            checks=(
                diagnostics.DiagnosticCheck("Python Version", "PASS", "OK"),
                diagnostics.DiagnosticCheck("Python Packages", "PASS", "OK"),
            ),
            missing_packages=(),
            available_models=("qwen2.5:3b",),
        ),
    )

    exit_code = app_main.main(["--cli"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Overall Status: READY" in captured.out
    assert cfg.log_file.exists()

    # Release log file handles cleanly.
    root_logger = logging.getLogger("deskpilot")
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        handler.close()


def test_main_check_returns_nonzero_when_failures_exist(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    monkeypatch.setattr(app_main, "load_config", lambda: cfg)
    monkeypatch.setattr(
        app_main,
        "run_startup_diagnostics",
        lambda c: diagnostics.DiagnosticReport(
            checks=(
                diagnostics.DiagnosticCheck(
                    "Ollama Local API", "FAIL", "Offline", "Run ollama serve"
                ),
            ),
            missing_packages=(),
            available_models=(),
        ),
    )

    assert app_main.main(["--check"]) == 1

    root_logger = logging.getLogger("deskpilot")
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        handler.close()


def test_ollama_client_check_health_uses_httpx_if_installed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path, ollama_model="qwen2.5:3b")
    client = OllamaClient(cfg)

    class FakeResponse:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"models": [{"name": "qwen2.5:3b"}]}

    class FakeHttpClient:
        def __init__(self, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> FakeHttpClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, url: str) -> FakeResponse:
            assert url == "http://localhost:11434/api/tags"
            return FakeResponse()

    fake_httpx = SimpleNamespace(
        Client=FakeHttpClient,
        ConnectError=ConnectionError,
        TimeoutException=TimeoutError,
        HTTPError=RuntimeError,
    )
    monkeypatch.setattr("core.llm_client._import_httpx", lambda: fake_httpx)

    available, models, msg = client.is_model_available()
    assert available is True
    assert models == ["qwen2.5:3b"]
    assert "available locally" in msg
