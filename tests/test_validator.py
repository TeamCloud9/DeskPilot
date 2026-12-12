"""Unit tests for Phase 4 intent validation, operation registry, and execution workflow."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from config import AppConfig
from core.execution_manager import ExecutionContext, ExecutionManager
from core.operation_registry import (
    OperationRegistry,
    ToolHandlerNotImplementedError,
)
from core.validator import (
    FileValidationError,
    IntentValidator,
    InvalidParametersError,
    OperationTypeMismatchError,
    UnknownOperationError,
    UnsafePathError,
)


def _setup_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "project"
    ws.mkdir()
    (ws / "a.pdf").write_bytes(b"%PDF-1.4 A")
    (ws / "b.pdf").write_bytes(b"%PDF-1.4 B")
    (ws / "sales.xlsx").write_bytes(b"PK\x03\x04xlsx")
    (ws / "notes.docx").write_bytes(b"PK\x03\x04docx")
    (ws / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    return ws


def _close_deskpilot_loggers() -> None:
    root_logger = logging.getLogger("deskpilot")
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        handler.close()


# ---------------------------------------------------------------------------
# Valid Model Outputs & Read/Write Execution Flow
# ---------------------------------------------------------------------------


def test_read_operation_executes_immediately_after_validation(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    registry = OperationRegistry.default()
    called: list[str] = []

    def fake_extract_pdf_text(ctx: ExecutionContext, params: Any) -> dict[str, Any]:
        called.append(ctx.input_files[0].name)
        return {"message": "Extracted text.", "text": "Hello DeskPilot"}

    registry.bind_handler("extract_pdf_text", fake_extract_pdf_text)
    manager = ExecutionManager(registry=registry, config=cfg)

    model_json = json.dumps(
        {
            "intent": "extract_pdf_text",
            "operation_type": "read",
            "files": ["a.pdf"],
            "parameters": {},
            "requires_confirmation": False,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )

    result = manager.submit(model_json, ws, instruction="Read a.pdf")
    assert result.status == "SUCCESS"
    assert result.operation_id == "extract_pdf_text"
    assert result.operation_type == "read"
    assert result.data["text"] == "Hello DeskPilot"
    assert called == ["a.pdf"]
    assert not manager.confirmation_manager.list_pending()

    history_lines = cfg.history_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(history_lines) == 1
    entry = json.loads(history_lines[0])
    assert entry["status"] == "SUCCESS"
    assert entry["operation_id"] == "extract_pdf_text"
    _close_deskpilot_loggers()


def test_write_operation_enters_pending_and_executes_only_after_approval(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    registry = OperationRegistry.default()
    invocations: list[Path] = []

    def fake_merge_pdfs(ctx: ExecutionContext, params: Any) -> dict[str, Any]:
        assert ctx.output_path is not None
        invocations.append(ctx.output_path)
        ctx.output_path.write_bytes(b"%PDF-1.4 MERGED")
        return {"message": f"Merged {len(ctx.input_files)} PDFs."}

    registry.bind_handler("merge_pdfs", fake_merge_pdfs)
    manager = ExecutionManager(registry=registry, config=cfg)

    model_json = json.dumps(
        {
            "intent": "merge_pdfs",
            "operation_type": "write",
            "files": ["a.pdf", "b.pdf"],
            "parameters": {"output_filename": "merged.pdf"},
            "requires_confirmation": True,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )

    pending_res = manager.submit(model_json, ws, instruction="Merge a.pdf and b.pdf")
    assert pending_res.status == "PENDING_CONFIRMATION"
    assert pending_res.confirmation is not None
    assert invocations == []
    assert not (ws / "merged.pdf").exists()

    conf_id = pending_res.confirmation.confirmation_id
    exec_res = manager.confirm_and_execute(conf_id, instruction="Merge a.pdf and b.pdf")
    assert exec_res.status == "SUCCESS"
    assert exec_res.output_files == ("merged.pdf",)
    assert (ws / "merged.pdf").exists()
    assert len(invocations) == 1

    # Replay of already-approved confirmation ID must be rejected.
    replay_res = manager.confirm_and_execute(conf_id)
    assert replay_res.status == "REJECTED"
    _close_deskpilot_loggers()


def test_collision_safe_and_overwrite_with_backup(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    (ws / "merged.pdf").write_bytes(b"EXISTING_ORIGINAL")
    cfg = AppConfig(base_dir=tmp_path)
    registry = OperationRegistry.default()

    def fake_merge_pdfs(ctx: ExecutionContext, params: Any) -> dict[str, Any]:
        assert ctx.output_path is not None
        ctx.output_path.write_bytes(b"NEW_CONTENT")
        return {"message": "Done"}

    registry.bind_handler("merge_pdfs", fake_merge_pdfs)
    manager = ExecutionManager(registry=registry, config=cfg)

    payload = {
        "intent": "merge_pdfs",
        "operation_type": "write",
        "files": ["a.pdf", "b.pdf"],
        "parameters": {"output_filename": "merged.pdf"},
        "requires_confirmation": True,
        "clarification_needed": False,
        "clarification_question": None,
    }

    # Default save_mode='collision_safe' creates merged_1.pdf without clobbering merged.pdf.
    res1 = manager.submit(payload, ws)
    assert res1.confirmation is not None
    assert res1.confirmation.target_exists is True
    assert res1.confirmation.collision_safe_output == "merged_1.pdf"

    exec1 = manager.confirm_and_execute(res1.confirmation.confirmation_id)
    assert exec1.status == "SUCCESS"
    assert exec1.output_files == ("merged_1.pdf",)
    assert (ws / "merged.pdf").read_bytes() == b"EXISTING_ORIGINAL"
    assert (ws / "merged_1.pdf").read_bytes() == b"NEW_CONTENT"

    # Explicit overwrite backs up merged.pdf before overwriting it.
    res2 = manager.submit(payload, ws)
    assert res2.confirmation is not None
    exec2 = manager.confirm_and_execute(
        res2.confirmation.confirmation_id,
        save_mode="overwrite",
    )
    assert exec2.status == "SUCCESS"
    assert exec2.output_files == ("merged.pdf",)
    assert exec2.backup_path is not None
    assert (ws / exec2.backup_path).read_bytes() == b"EXISTING_ORIGINAL"
    assert (ws / "merged.pdf").read_bytes() == b"NEW_CONTENT"
    _close_deskpilot_loggers()


def test_cancelling_pending_write_prevents_execution(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    registry = OperationRegistry.default()
    called = False

    def fake_dedup(ctx: ExecutionContext, params: Any) -> dict[str, Any]:
        nonlocal called
        called = True
        return {}

    registry.bind_handler("remove_xlsx_duplicates", fake_dedup)
    manager = ExecutionManager(registry=registry, config=cfg)

    res = manager.submit(
        {
            "intent": "remove_xlsx_duplicates",
            "operation_type": "write",
            "files": ["sales.xlsx"],
            "parameters": {"output_filename": "sales_clean.xlsx"},
            "requires_confirmation": True,
            "clarification_needed": False,
            "clarification_question": None,
        },
        ws,
    )
    assert res.status == "PENDING_CONFIRMATION" and res.confirmation is not None
    conf_id = res.confirmation.confirmation_id

    cancel_res = manager.cancel_pending(conf_id, reason="User changed mind")
    assert cancel_res.status == "CANCELLED"
    assert not called
    assert manager.confirm_and_execute(conf_id).status == "REJECTED"
    _close_deskpilot_loggers()


def test_default_placeholder_handler_fails_safely(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    manager = ExecutionManager(config=cfg)

    res = manager.submit(
        {
            "intent": "count_pdf_pages",
            "operation_type": "read",
            "files": ["a.pdf"],
            "parameters": {},
            "requires_confirmation": False,
            "clarification_needed": False,
            "clarification_question": None,
        },
        ws,
    )
    assert res.status == "FAILED"
    assert res.error_type == ToolHandlerNotImplementedError.__name__
    _close_deskpilot_loggers()


# ---------------------------------------------------------------------------
# Invalid & Ambiguous Model Outputs
# ---------------------------------------------------------------------------


def test_ambiguous_request_returns_clarification_needed(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    manager = ExecutionManager(config=cfg)

    res = manager.submit(
        json.dumps(
            {
                "intent": None,
                "operation_type": "read",
                "files": [],
                "parameters": {},
                "requires_confirmation": False,
                "clarification_needed": True,
                "clarification_question": "Which PDF files do you want to merge?",
            }
        ),
        ws,
    )
    assert res.status == "CLARIFICATION_NEEDED"
    assert res.clarification_question == "Which PDF files do you want to merge?"
    _close_deskpilot_loggers()


def test_ambiguous_request_without_question_is_rejected(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    cfg = AppConfig(base_dir=tmp_path)
    manager = ExecutionManager(config=cfg)

    res = manager.submit(
        {
            "intent": None,
            "operation_type": "read",
            "files": [],
            "parameters": {},
            "requires_confirmation": False,
            "clarification_needed": True,
            "clarification_question": "   ",
        },
        ws,
    )
    assert res.status == "REJECTED"
    _close_deskpilot_loggers()


def test_unknown_operation_rejected(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    validator = IntentValidator()
    with pytest.raises(UnknownOperationError):
        validator.validate(
            {
                "intent": "compress_everything_forever",
                "operation_type": "write",
                "files": ["a.pdf"],
                "parameters": {},
                "requires_confirmation": True,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )


def test_operation_type_mismatch_rejected(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    validator = IntentValidator()
    with pytest.raises(OperationTypeMismatchError):
        validator.validate(
            {
                "intent": "merge_pdfs",
                "operation_type": "read",
                "files": ["a.pdf", "b.pdf"],
                "parameters": {"output_filename": "out.pdf"},
                "requires_confirmation": False,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )


@pytest.mark.parametrize(
    "intent,op_type,files,params,req_conf",
    [
        ("search_pdf_text", "read", ["a.pdf"], {}, False),
        ("extract_pdf_pages", "write", ["a.pdf"], {"pages": [0]}, True),
        ("merge_pdfs", "write", ["a.pdf", "b.pdf"], {"unknown_extra": 123}, True),
        ("find_files", "read", [], {}, False),
        ("resize_or_rotate_image", "write", ["photo.png"], {}, True),
    ],
)
def test_invalid_parameters_rejected(
    tmp_path: Path,
    intent: str,
    op_type: str,
    files: list[str],
    params: dict[str, Any],
    req_conf: bool,
) -> None:
    ws = _setup_workspace(tmp_path)
    validator = IntentValidator()
    with pytest.raises(InvalidParametersError):
        validator.validate(
            {
                "intent": intent,
                "operation_type": op_type,
                "files": files,
                "parameters": params,
                "requires_confirmation": req_conf,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )


def test_file_existence_count_and_extension_validation(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    validator = IntentValidator()

    # Missing file
    with pytest.raises(FileValidationError, match="not found"):
        validator.validate(
            {
                "intent": "extract_pdf_text",
                "operation_type": "read",
                "files": ["missing.pdf"],
                "parameters": {},
                "requires_confirmation": False,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )

    # Too few files for merge_pdfs
    with pytest.raises(FileValidationError, match="at least 2"):
        validator.validate(
            {
                "intent": "merge_pdfs",
                "operation_type": "write",
                "files": ["a.pdf"],
                "parameters": {"output_filename": "out.pdf"},
                "requires_confirmation": True,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )

    # Wrong extension (notes.docx passed to extract_pdf_text)
    with pytest.raises(FileValidationError, match="Unsupported file extension"):
        validator.validate(
            {
                "intent": "extract_pdf_text",
                "operation_type": "read",
                "files": ["notes.docx"],
                "parameters": {},
                "requires_confirmation": False,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )


def test_invalid_output_extension_rejected(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
    validator = IntentValidator()
    with pytest.raises(UnsafePathError, match="extension"):
        validator.validate(
            {
                "intent": "merge_pdfs",
                "operation_type": "write",
                "files": ["a.pdf", "b.pdf"],
                "parameters": {"output_filename": "out.docx"},
                "requires_confirmation": True,
                "clarification_needed": False,
                "clarification_question": None,
            },
            ws,
        )
