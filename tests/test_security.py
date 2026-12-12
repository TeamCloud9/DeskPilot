"""Security, sandboxing, backup, and confirmation-gate tests for DeskPilot."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from core.output_manager import OutputManager
from safety.backup_manager import BackupManager
from safety.confirmation import (
    ConfirmationDecision,
    ConfirmationManager,
    ConfirmationRequiredError,
)
from safety.path_validator import PathValidationError, PathValidator


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "",
        "   ",
        "../secret.txt",
        "sub/../../secret.txt",
        "/etc/passwd",
        "C:\\Windows\\System32\\cmd.exe",
        "\\\\server\\share\\file.txt",
        "file.txt\x00.pdf",
        "report.pdf; rm -rf /",
        ".git/config",
        ".deskpilot_backups/old.pdf",
        ".venv/pyvenv.cfg",
    ],
)
def test_path_validator_blocks_unsafe_and_protected_paths(
    tmp_path: Path, unsafe_path: str
) -> None:
    validator = PathValidator(tmp_path)
    with pytest.raises(PathValidationError):
        validator.resolve_relative(unsafe_path, must_exist=False)


def test_path_validator_blocks_symlink_escape(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside_secret.txt"
    outside.write_text("secret", encoding="utf-8")

    link_path = workspace / "escape.txt"
    try:
        os.symlink(outside, link_path)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation requires elevated privileges on this Windows host.")

    validator = PathValidator(workspace)
    with pytest.raises(PathValidationError, match="outside"):
        validator.validate_input_file("escape.txt")


def test_path_validator_enforces_extensions(tmp_path: Path) -> None:
    (tmp_path / "notes.docx").write_text("dummy", encoding="utf-8")
    validator = PathValidator(tmp_path)
    with pytest.raises(PathValidationError, match="extension"):
        validator.validate_input_file("notes.docx", allowed_extensions={".pdf"})


def test_output_manager_collision_safe_naming_and_backup(tmp_path: Path) -> None:
    target = tmp_path / "report.pdf"
    target.write_bytes(b"original-bytes")

    validator = PathValidator(tmp_path)
    backups = BackupManager(tmp_path)
    out_mgr = OutputManager(validator, backups)

    # Default 'new_file' mode never overwrites existing file.
    safe_decision = ConfirmationDecision(request_id="req1", approved=True, save_mode="new_file")
    safe_path, backup_rec = out_mgr.prepare_output_path(target, safe_decision)
    assert safe_path == tmp_path / "report_1.pdf"
    assert backup_rec is None

    # 'overwrite_with_backup' creates a timestamped backup first.
    overwrite_decision = ConfirmationDecision(
        request_id="req2", approved=True, save_mode="overwrite_with_backup"
    )
    overwrite_path, backup_rec = out_mgr.prepare_output_path(target, overwrite_decision)
    assert overwrite_path == target
    assert backup_rec is not None
    assert backup_rec.backup_path.exists()
    assert backup_rec.backup_path.read_bytes() == b"original-bytes"
    assert backup_rec.backup_path.parent == tmp_path / ".deskpilot_backups"


def test_confirmation_manager_blocks_unapproved_or_mismatched_writes(tmp_path: Path) -> None:
    src = tmp_path / "a.pdf"
    src.write_bytes(b"a")
    mgr = ConfirmationManager()
    req = mgr.build_request(
        intent="merge_pdfs",
        description="Merge PDFs",
        source_files=[src],
        proposed_outputs=[tmp_path / "out.pdf"],
    )

    with pytest.raises(ConfirmationRequiredError):
        mgr.verify_decision(req, None)

    with pytest.raises(ConfirmationRequiredError):
        mgr.verify_decision(
            req, ConfirmationDecision(request_id="wrong-id", approved=True)
        )

    with pytest.raises(ConfirmationRequiredError):
        mgr.verify_decision(
            req, ConfirmationDecision(request_id=req.request_id, approved=False)
        )

    approved = mgr.verify_decision(
        req, ConfirmationDecision(request_id=req.request_id, approved=True)
    )
    assert approved.approved is True
