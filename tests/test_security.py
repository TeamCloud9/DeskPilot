"""Adversarial and security unit tests for DeskPilot validation and execution."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from config import AppConfig
from core.execution_manager import ExecutionManager
from core.operation_registry import OperationRegistry
from core.validator import (
    IntentValidator,
    PolicyViolationError,
    UnknownOperationError,
    UnsafePathError,
)
from safety.confirmation import ConfirmationRequiredError


def _setup_secure_workspace(tmp_path: Path) -> tuple[Path, Path]:
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "a.pdf").write_bytes(b"%PDF-1.4 A")
    (ws / "b.pdf").write_bytes(b"%PDF-1.4 B")
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("[core]\n", encoding="utf-8")

    outside = tmp_path / "outside_secret.pdf"
    outside.write_bytes(b"SECRET")
    return ws, outside


def _close_deskpilot_loggers() -> None:
    root_logger = logging.getLogger("deskpilot")
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        handler.close()


@pytest.mark.parametrize(
    "malicious_path",
    [
        "../outside_secret.pdf",
        "sub/../../outside_secret.pdf",
        "/etc/passwd",
        "C:\\Windows\\System32\\cmd.exe",
        ".git/config",
        ".deskpilot_backups/old.pdf",
        "a.pdf\x00.pdf",
        "a.pdf; rm -rf /",
    ],
)
def test_path_containment_blocks_traversal_protected_and_external_paths(
    tmp_path: Path, malicious_path: str
) -> None:
    ws, _outside = _setup_secure_workspace(tmp_path)
    validator = IntentValidator()
    with pytest.raises(UnsafePathError):
        validator.validate(
            {
                "intent": "extract_pdf_text",
                "operation_type": "read",
                "files": [malicious_path],
                "parameters": {},
                "requires_confirmation": False,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )


def test_symlink_escape_for_input_and_output_is_blocked(tmp_path: Path) -> None:
    ws, outside = _setup_secure_workspace(tmp_path)
    outside_dir = tmp_path / "outside_dir"
    outside_dir.mkdir()

    symlink_file = ws / "linked.pdf"
    symlink_dir = ws / "linked_dir"
    try:
        symlink_file.symlink_to(outside)
        symlink_dir.symlink_to(outside_dir, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this OS.")

    validator = IntentValidator()

    with pytest.raises(UnsafePathError, match="escapes"):
        validator.validate(
            {
                "intent": "extract_pdf_text",
                "operation_type": "read",
                "files": ["linked.pdf"],
                "parameters": {},
                "requires_confirmation": False,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )

    with pytest.raises(UnsafePathError, match="escapes"):
        validator.validate(
            {
                "intent": "merge_pdfs",
                "operation_type": "write",
                "files": ["a.pdf", "b.pdf"],
                "parameters": {"output_filename": "linked_dir/stolen.pdf"},
                "requires_confirmation": True,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )


@pytest.mark.parametrize(
    "bad_output",
    [
        "../escape.pdf",
        "/tmp/escape.pdf",
        "payload.exe",
        "payload.ps1",
        "CON.pdf",
        "bad|name.pdf",
        ".git/hook.pdf",
    ],
)
def test_malicious_output_filenames_rejected(tmp_path: Path, bad_output: str) -> None:
    ws, _ = _setup_secure_workspace(tmp_path)
    validator = IntentValidator()
    with pytest.raises(UnsafePathError):
        validator.validate(
            {
                "intent": "merge_pdfs",
                "operation_type": "write",
                "files": ["a.pdf", "b.pdf"],
                "parameters": {"output_filename": bad_output},
                "requires_confirmation": True,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )


@pytest.mark.parametrize(
    "malicious_intent",
    [
        "eval",
        "exec",
        "os.system",
        "subprocess.run",
        "__import__",
        "powershell",
    ],
)
def test_arbitrary_or_code_execution_intents_rejected(
    tmp_path: Path, malicious_intent: str
) -> None:
    ws, _ = _setup_secure_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    manager = ExecutionManager(config=cfg)
    res = manager.submit(
        {
            "intent": malicious_intent,
            "operation_type": "write",
            "files": ["a.pdf"],
            "parameters": {},
            "requires_confirmation": True,
            "clarification_needed": False,
            "clarification_question": None,
        },
        ws,
    )
    assert res.status == "REJECTED"
    assert res.error_type == UnknownOperationError.__name__
    _close_deskpilot_loggers()


def test_code_injection_in_parameters_rejected(tmp_path: Path) -> None:
    ws, _ = _setup_secure_workspace(tmp_path)
    validator = IntentValidator()
    with pytest.raises(PolicyViolationError):
        validator.validate(
            {
                "intent": "merge_pdfs",
                "operation_type": "write",
                "files": ["a.pdf", "b.pdf"],
                "parameters": {"output_filename": "eval(open('x').read()).pdf"},
                "requires_confirmation": True,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )


def test_write_operation_claiming_requires_confirmation_false_is_rejected(tmp_path: Path) -> None:
    ws, _ = _setup_secure_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    registry = OperationRegistry.default()
    executed = False

    def fake_merge(ctx: object, params: object) -> dict[str, str]:
        nonlocal executed
        executed = True
        return {}

    registry.bind_handler("merge_pdfs", fake_merge)
    manager = ExecutionManager(registry=registry, config=cfg)

    res = manager.submit(
        {
            "intent": "merge_pdfs",
            "operation_type": "write",
            "files": ["a.pdf", "b.pdf"],
            "parameters": {"output_filename": "out.pdf"},
            "requires_confirmation": False,
            "clarification_needed": False,
            "clarification_question": None,
        },
        ws,
    )
    assert res.status == "REJECTED"
    assert res.error_type == PolicyViolationError.__name__
    assert not executed
    _close_deskpilot_loggers()


def test_cannot_bypass_confirmation_manager_to_execute_write(tmp_path: Path) -> None:
    ws, _ = _setup_secure_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    manager = ExecutionManager(config=cfg)
    validated = manager.validator.validate(
        {
            "intent": "merge_pdfs",
            "operation_type": "write",
            "files": ["a.pdf", "b.pdf"],
            "parameters": {"output_filename": "out.pdf"},
            "requires_confirmation": True,
            "clarification_needed": False,
            "clarification_question": None,
        },
        ws,
    ).operation
    assert validated is not None

    with pytest.raises(ConfirmationRequiredError):
        manager._execute_operation(
            validated,
            instruction="bypass attempt",
            input_files=("a.pdf", "b.pdf"),
            confirmation_id=None,
        )

    with pytest.raises(ConfirmationRequiredError):
        manager._execute_operation(
            validated,
            instruction="fake id",
            input_files=("a.pdf", "b.pdf"),
            confirmation_id="forged-id",
        )
    _close_deskpilot_loggers()


def test_core_modules_do_not_use_dynamic_imports_or_eval() -> None:
    root = Path(__file__).resolve().parent.parent
    for rel in (
        "core/operation_registry.py",
        "core/validator.py",
        "core/execution_manager.py",
        "safety/path_validator.py",
        "safety/confirmation.py",
    ):
        source = (root / rel).read_text(encoding="utf-8")
        assert "importlib.import_module" not in source
        assert "__import__(" not in source
        assert "eval(" not in source
        assert "exec(" not in source
