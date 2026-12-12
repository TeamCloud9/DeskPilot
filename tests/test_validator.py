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
