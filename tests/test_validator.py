"""Tests for core/validator.py and full operation registry coverage."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.execution_manager import verify_registry_coverage
from core.intent_parser import DisallowedOperationError, IntentEnvelope, IntentValidationError
from core.operation_registry import OPERATION_REGISTRY
from core.validator import OPERATION_VALIDATION_SPECS, Validator
from safety.path_validator import PathValidator


def test_all_allowlisted_operations_have_validation_and_handlers() -> None:
    assert set(OPERATION_REGISTRY.keys()) == set(OPERATION_VALIDATION_SPECS.keys())
    assert verify_registry_coverage() == set()


def test_validator_rejects_wrong_file_count_and_extension(tmp_path: Path) -> None:
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "b.docx").write_text("not a pdf", encoding="utf-8")

    validator = Validator(PathValidator(tmp_path))

    # merge_pdfs requires >= 2 files
    one_file = IntentEnvelope(
        intent="merge_pdfs",
        operation_type="write",
        files=["a.pdf"],
        parameters={"output_filename": "out.pdf"},
        requires_confirmation=True,
    )
    with pytest.raises(IntentValidationError, match="at least 2"):
        validator.validate(one_file)

    # merge_pdfs rejects .docx input
    wrong_ext = IntentEnvelope(
        intent="merge_pdfs",
        operation_type="write",
        files=["a.pdf", "b.docx"],
        parameters={"output_filename": "out.pdf"},
        requires_confirmation=True,
    )
    with pytest.raises(IntentValidationError, match="extension"):
        validator.validate(wrong_ext)


def test_validator_rejects_extra_parameters_and_traversal_in_output_filename(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "b.pdf").write_bytes(b"%PDF-1.4")
    validator = Validator(PathValidator(tmp_path))

    extra_param = IntentEnvelope(
        intent="merge_pdfs",
        operation_type="write",
        files=["a.pdf", "b.pdf"],
        parameters={"output_filename": "out.pdf", "unexpected": 123},
        requires_confirmation=True,
    )
    with pytest.raises(IntentValidationError, match="Invalid parameters"):
        validator.validate(extra_param)

    traversal_output = IntentEnvelope(
        intent="merge_pdfs",
        operation_type="write",
        files=["a.pdf", "b.pdf"],
        parameters={"output_filename": "../escaped.pdf"},
        requires_confirmation=True,
    )
    with pytest.raises(IntentValidationError, match="traversal"):
        validator.validate(traversal_output)


def test_validator_rejects_unknown_operation(tmp_path: Path) -> None:
    validator = Validator(PathValidator(tmp_path))
    unknown = IntentEnvelope(
        intent="delete_system32",
        operation_type="write",
        files=[],
        parameters={},
        requires_confirmation=True,
    )
    with pytest.raises(DisallowedOperationError):
        validator.validate(unknown)


def test_validator_create_docx_accepts_output_docx_in_files(tmp_path: Path) -> None:
    validator = Validator(PathValidator(tmp_path))
    envelope = IntentEnvelope(
        intent="create_docx",
        operation_type="write",
        files=["notes.docx"],
        parameters={"title": "notes", "content": "Hello from DeskPilot"},
        requires_confirmation=True,
    )
    validated = validator.validate(envelope)
    assert validated.input_files == ()
    assert validated.proposed_outputs == (tmp_path.resolve() / "notes.docx",)


def test_validator_remaps_convert_image_format_pdf_to_images_to_pdf(tmp_path: Path) -> None:
    (tmp_path / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "b.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    validator = Validator(PathValidator(tmp_path))
    envelope = IntentEnvelope(
        intent="convert_image_format",
        operation_type="write",
        files=["a.png", "b.png"],
        parameters={"target_format": "pdf", "output_dir": "first.pdf"},
        requires_confirmation=True,
    )
    validated = validator.validate(envelope)
    assert validated.intent == "images_to_pdf"
    assert validated.proposed_outputs == (tmp_path.resolve() / "first.pdf",)


def test_validator_clears_echoed_files_for_directory_operations(tmp_path: Path) -> None:
    validator = Validator(PathValidator(tmp_path))
    envelope = IntentEnvelope(
        intent="find_duplicate_files",
        operation_type="read",
        files=["a.pdf", "b.pdf"],
        parameters={},
        requires_confirmation=False,
    )
    validated = validator.validate(envelope)
    assert validated.intent == "find_duplicate_files"
    assert validated.input_files == ()


def test_validator_uses_default_when_llm_sends_null_for_non_null_default_param(tmp_path: Path) -> None:
    (tmp_path / "sales.xlsx").write_bytes(b"PK\x03\x04")
    validator = Validator(PathValidator(tmp_path))
    envelope = IntentEnvelope(
        intent="read_xlsx",
        operation_type="read",
        files=["sales.xlsx"],
        parameters={"sheet_name": None, "max_rows": None},
        requires_confirmation=False,
    )
    validated = validator.validate(envelope)
    assert validated.parameters.max_rows == 50
