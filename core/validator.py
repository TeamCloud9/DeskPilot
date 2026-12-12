"""Strict intent and parameter validator for DeskPilot.

Validates raw model outputs against the DeskPilot JSON contract, operation
registry allowlist, operation type, per-operation Pydantic schemas, file
existence, extensions, path containment, and output filenames.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from core.intent_parser import (
    DisallowedOperationError,
    IntentEnvelope,
    IntentValidationError,
    MalformedModelResponseError,
    _scan_parameters_for_code_injection,
    extract_json_object,
)
from core.operation_registry import OperationRegistry, OperationSpec
from core.output_manager import OutputManager, OutputTargetPreview
from safety.backup_manager import BackupManager
from safety.path_validator import PathSecurityError, PathValidationError, PathValidator


_CLARIFICATION_PLACEHOLDERS = frozenset({"", "clarify", "clarification", "unknown", "none"})


class UnknownOperationError(DisallowedOperationError):
    """Raised when the model outputs an operation ID outside the allowlist."""


class OperationTypeMismatchError(IntentValidationError):
    """Raised when model operation_type conflicts with the registry definition."""


class InvalidParametersError(IntentValidationError):
    """Raised when operation parameters fail strict schema validation."""


class FileValidationError(IntentValidationError):
    """Raised when input files fail count, existence, or extension checks."""


class UnsafePathError(IntentValidationError):
    """Raised when any input or output path violates containment or filename safety."""


class PolicyViolationError(IntentValidationError):
    """Raised when model output violates read/write confirmation or anti-code rules."""


@dataclass(frozen=True)
class ValidatedOperation:
    """Fully validated operation ready for immediate read or pending write confirmation."""

    spec: OperationSpec
    envelope: IntentEnvelope
    params: BaseModel
    project_root: Path
    resolved_files: tuple[Path, ...]
    proposed_output: OutputTargetPreview | None = None
    proposed_output_dir: Path | None = None


@dataclass(frozen=True)
class ValidationResult:
    """Result of validating a raw model response."""

    status: Literal["VALID", "CLARIFICATION_NEEDED"]
    operation: ValidatedOperation | None = None
    clarification_question: str | None = None
    envelope: IntentEnvelope | None = None


class IntentValidator:
    """Validates model outputs before any deterministic Python handler can run."""

    def __init__(self, registry: OperationRegistry | None = None) -> None:
        self.registry = registry or OperationRegistry.default()

    def validate(
        self,
        raw_model_output: str | dict[str, Any] | IntentEnvelope,
        project_dir: Path | str,
    ) -> ValidationResult:
        """Validate model output against schema, allowlist, paths, and policy rules."""
        try:
            path_validator = PathValidator(project_dir)
        except PathValidationError as exc:
            raise UnsafePathError(str(exc)) from exc

        envelope = self._parse_envelope(raw_model_output)

        try:
            _scan_parameters_for_code_injection(envelope.parameters)
        except DisallowedOperationError as exc:
            raise PolicyViolationError(str(exc)) from exc

        if envelope.clarification_needed:
            return self._validate_clarification(envelope)

        raw_intent = (envelope.intent or "").strip()
        if not raw_intent:
            raise UnknownOperationError(
                "Missing operation ID ('intent') when clarification_needed is false."
            )

        spec = self.registry.get(raw_intent)
        if spec is None:
            raise UnknownOperationError(
                f"Operation {raw_intent!r} is not in the approved DeskPilot registry."
            )

        if envelope.operation_type != spec.operation_type:
            raise OperationTypeMismatchError(
                f"Operation '{spec.name}' is classified as '{spec.operation_type}', "
                f"but model returned '{envelope.operation_type}'."
            )

        if spec.operation_type == "write" and not envelope.requires_confirmation:
            raise PolicyViolationError(
                f"Write operation '{spec.name}' must have requires_confirmation=true."
            )

        try:
            validated_params = spec.param_schema.model_validate(envelope.parameters)
        except ValidationError as exc:
            raise InvalidParametersError(
                f"Invalid parameters for '{spec.name}': {exc}"
            ) from exc

        resolved_files = self._validate_files(spec, envelope.files, path_validator)
        self._validate_parameter_paths(spec, validated_params, resolved_files, path_validator)

        output_preview, output_dir = self._validate_outputs(
            spec,
            validated_params,
            resolved_files,
            path_validator,
        )

        operation = ValidatedOperation(
            spec=spec,
            envelope=envelope,
            params=validated_params,
            project_root=path_validator.project_root,
            resolved_files=resolved_files,
            proposed_output=output_preview,
            proposed_output_dir=output_dir,
        )
        return ValidationResult(
            status="VALID",
            operation=operation,
            envelope=envelope,
        )

    def _parse_envelope(
        self, raw_model_output: str | dict[str, Any] | IntentEnvelope
    ) -> IntentEnvelope:
        if isinstance(raw_model_output, IntentEnvelope):
            return raw_model_output
        if isinstance(raw_model_output, str):
            payload = extract_json_object(raw_model_output)
        elif isinstance(raw_model_output, dict):
            payload = raw_model_output
        else:
            raise MalformedModelResponseError(
                f"Unsupported model output type: {type(raw_model_output).__name__}."
            )
        try:
            return IntentEnvelope.model_validate(payload)
        except ValidationError as exc:
            raise IntentValidationError(f"Response failed DeskPilot schema: {exc}") from exc

    def _validate_clarification(self, envelope: IntentEnvelope) -> ValidationResult:
        question = (envelope.clarification_question or "").strip()
        if not question:
            raise IntentValidationError(
                "Ambiguous response must provide a non-empty clarification_question."
            )
        candidate_intent = (envelope.intent or "").strip()
        if (
            candidate_intent.lower() not in _CLARIFICATION_PLACEHOLDERS
            and not self.registry.contains(candidate_intent)
        ):
            raise UnknownOperationError(
                f"Disallowed operation {candidate_intent!r} in clarification response."
            )
        return ValidationResult(
            status="CLARIFICATION_NEEDED",
            clarification_question=question,
            envelope=envelope,
        )

    def _validate_files(
        self,
        spec: OperationSpec,
        files: list[str],
        path_validator: PathValidator,
    ) -> tuple[Path, ...]:
        rule = spec.file_rule
        count = len(files)
        if count < rule.min_files:
            raise FileValidationError(
                f"Operation '{spec.name}' requires at least {rule.min_files} file(s), got {count}."
            )
        if rule.max_files is not None and count > rule.max_files:
            raise FileValidationError(
                f"Operation '{spec.name}' accepts at most {rule.max_files} file(s), got {count}."
            )

        resolved: list[Path] = []
        for raw_file in files:
            try:
                path = path_validator.validate_input_file(
                    raw_file,
                    allowed_extensions=rule.allowed_extensions,
                    must_exist=rule.must_exist,
                )
            except PathSecurityError as exc:
                raise UnsafePathError(str(exc)) from exc
            except PathValidationError as exc:
                raise FileValidationError(str(exc)) from exc
            resolved.append(path)
        return tuple(resolved)

    def _validate_parameter_paths(
        self,
        spec: OperationSpec,
        params: BaseModel,
        resolved_files: tuple[Path, ...],
        path_validator: PathValidator,
    ) -> None:
        if hasattr(params, "subpath"):
            subpath_val = getattr(params, "subpath")
            if isinstance(subpath_val, str) and subpath_val.strip():
                try:
                    path_validator.validate_subpath(
                        subpath_val,
                        must_exist=True,
                        expect_dir=True,
                    )
                except PathValidationError as exc:
                    raise UnsafePathError(str(exc)) from exc

        if spec.name == "rename_files":
            new_names = getattr(params, "new_names", None)
            if new_names is not None:
                if len(new_names) != len(resolved_files):
                    raise InvalidParametersError(
                        f"rename_files 'new_names' length ({len(new_names)}) must match "
                        f"'files' length ({len(resolved_files)})."
                    )
                for target_name in new_names:
                    try:
                        path_validator.validate_output_filename(target_name)
                    except PathValidationError as exc:
                        raise UnsafePathError(str(exc)) from exc

    def _validate_outputs(
        self,
        spec: OperationSpec,
        params: BaseModel,
        resolved_files: tuple[Path, ...],
        path_validator: PathValidator,
    ) -> tuple[OutputTargetPreview | None, Path | None]:
        rule = spec.file_rule
        output_preview: OutputTargetPreview | None = None
        output_dir: Path | None = None

        if rule.output_field:
            raw_output = getattr(params, rule.output_field, None)
            if not raw_output:
                if rule.default_output_filename:
                    raw_output = rule.default_output_filename
                elif resolved_files:
                    first = resolved_files[0]
                    raw_output = f"{first.stem}_edited{first.suffix}"

            if raw_output:
                backup_manager = BackupManager(path_validator.project_root)
                output_manager = OutputManager(path_validator, backup_manager)
                try:
                    output_preview = output_manager.preview_target(
                        raw_output,
                        expected_extensions=rule.output_extensions,
                    )
                except PathValidationError as exc:
                    raise UnsafePathError(str(exc)) from exc

        if rule.output_dir_field:
            raw_dir = getattr(params, rule.output_dir_field, None)
            if isinstance(raw_dir, str) and raw_dir.strip():
                try:
                    output_dir = path_validator.validate_subpath(
                        raw_dir,
                        must_exist=False,
                        expect_dir=False,
                    )
                except PathValidationError as exc:
                    raise UnsafePathError(str(exc)) from exc

        return output_preview, output_dir
