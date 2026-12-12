"""Execution manager orchestrating validation, read/write gating, and audit logging."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Literal

from config import AppConfig, load_config
from core.intent_parser import IntentEnvelope, IntentParseError
from core.logger import get_logger
from core.operation_registry import OperationRegistry
from core.output_manager import OutputManager, SaveMode
from core.validator import IntentValidator, ValidatedOperation
from safety.backup_manager import BackupManager
from safety.confirmation import (
    ConfirmationError,
    ConfirmationManager,
    ConfirmationRequiredError,
    PendingConfirmation,
)
from safety.path_validator import PathValidator


logger = get_logger("execution")

ExecutionStatus = Literal[
    "CLARIFICATION_NEEDED",
    "REJECTED",
    "PENDING_CONFIRMATION",
    "CANCELLED",
    "SUCCESS",
    "FAILED",
]


@dataclass(frozen=True)
class ExecutionContext:
    """Validated runtime context passed to a deterministic Python tool function."""

    project_root: Path
    input_files: tuple[Path, ...]
    output_path: Path | None = None
    output_dir: Path | None = None
    backup_path: Path | None = None
    save_mode: SaveMode | None = None


@dataclass(frozen=True)
class ExecutionResult:
    """Structured outcome returned to the UI/caller and recorded in execution history."""

    status: ExecutionStatus
    operation_id: str | None = None
    operation_type: Literal["read", "write"] | None = None
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    output_files: tuple[str, ...] = ()
    backup_path: str | None = None
    clarification_question: str | None = None
    confirmation: PendingConfirmation | None = None
    error: str | None = None
    error_type: str | None = None
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )


class ExecutionManager:
    """Coordinates validation, read/write separation, confirmation gating, and logging."""

    def __init__(
        self,
        *,
        registry: OperationRegistry | None = None,
        confirmation_manager: ConfirmationManager | None = None,
        config: AppConfig | None = None,
    ) -> None:
        self.config = config or load_config()
        self.registry = registry or OperationRegistry.default()
        self.validator = IntentValidator(self.registry)
        self.confirmation_manager = confirmation_manager or ConfirmationManager()

    def submit(
        self,
        raw_model_output: str | dict[str, Any] | IntentEnvelope,
        project_dir: Path | str,
        *,
        instruction: str = "",
    ) -> ExecutionResult:
        """Validate model output and either clarify, run read-only, or queue write confirmation."""
        try:
            validation = self.validator.validate(raw_model_output, project_dir)
        except IntentParseError as exc:
            result = ExecutionResult(
                status="REJECTED",
                message="Operation rejected by validator.",
                error=str(exc),
                error_type=type(exc).__name__,
            )
            logger.warning("Validation rejected (%s): %s", type(exc).__name__, exc)
            self._record_audit(result, instruction=instruction, input_files=())
            return result

        if validation.status == "CLARIFICATION_NEEDED":
            candidate_id = validation.envelope.intent if validation.envelope else None
            result = ExecutionResult(
                status="CLARIFICATION_NEEDED",
                operation_id=candidate_id,
                message="Clarification required before executing.",
                clarification_question=validation.clarification_question,
            )
            logger.info("Clarification requested: %s", validation.clarification_question)
            self._record_audit(result, instruction=instruction, input_files=())
            return result

        assert validation.operation is not None
        operation = validation.operation
        path_validator = PathValidator(operation.project_root)
        rel_inputs = tuple(path_validator.to_relative(p) for p in operation.resolved_files)

        if operation.spec.operation_type == "read":
            return self._execute_operation(
                operation,
                instruction=instruction,
                input_files=rel_inputs,
                confirmation_id=None,
            )

        # Write operations ALWAYS enter pending confirmation and never execute immediately.
        pending = self.confirmation_manager.create_pending(operation)
        result = ExecutionResult(
            status="PENDING_CONFIRMATION",
            operation_id=operation.spec.name,
            operation_type="write",
            message=(
                f"Write operation '{operation.spec.name}' requires explicit user confirmation."
            ),
            confirmation=pending,
        )
        logger.info(
            "Write operation '%s' placed in PENDING_CONFIRMATION (id=%s)",
            operation.spec.name,
            pending.confirmation_id,
        )
        self._record_audit(
            result,
            instruction=instruction,
            input_files=rel_inputs,
            confirmation_id=pending.confirmation_id,
        )
        return result

    def confirm_and_execute(
        self,
        confirmation_id: str,
        *,
        save_mode: SaveMode = "collision_safe",
        custom_output_filename: str | None = None,
        instruction: str = "",
    ) -> ExecutionResult:
        """Approve a pending write operation and execute its deterministic Python handler."""
        try:
            pending, _decision = self.confirmation_manager.approve(
                confirmation_id,
                save_mode=save_mode,
                custom_output_filename=custom_output_filename,
            )
        except ConfirmationError as exc:
            result = ExecutionResult(
                status="REJECTED",
                message="Write confirmation could not be approved.",
                error=str(exc),
                error_type=type(exc).__name__,
            )
            logger.warning("Confirmation approval failed (%s): %s", confirmation_id, exc)
            self._record_audit(
                result,
                instruction=instruction,
                input_files=(),
                confirmation_id=confirmation_id,
            )
            return result

        return self._execute_operation(
            pending.operation,
            instruction=instruction,
            input_files=pending.input_files,
            confirmation_id=confirmation_id,
            save_mode=save_mode,
            custom_output_filename=custom_output_filename,
        )

    def cancel_pending(
        self,
        confirmation_id: str,
        *,
        reason: str | None = None,
        instruction: str = "",
    ) -> ExecutionResult:
        """Cancel a pending write operation so it never executes."""
        try:
            pending, decision = self.confirmation_manager.reject(
                confirmation_id,
                reason=reason,
            )
        except ConfirmationError as exc:
            result = ExecutionResult(
                status="REJECTED",
                message="Could not cancel confirmation.",
                error=str(exc),
                error_type=type(exc).__name__,
            )
            self._record_audit(
                result,
                instruction=instruction,
                input_files=(),
                confirmation_id=confirmation_id,
            )
            return result

        result = ExecutionResult(
            status="CANCELLED",
            operation_id=pending.operation_id,
            operation_type="write",
            message=decision.reason or "Write operation cancelled by user.",
        )
        logger.info(
            "Write operation '%s' cancelled (id=%s)",
            pending.operation_id,
            confirmation_id,
        )
        self._record_audit(
            result,
            instruction=instruction,
            input_files=pending.input_files,
            confirmation_id=confirmation_id,
        )
        return result

    def _execute_operation(
        self,
        operation: ValidatedOperation,
        *,
        instruction: str,
        input_files: tuple[str, ...],
        confirmation_id: str | None,
        save_mode: SaveMode = "collision_safe",
        custom_output_filename: str | None = None,
    ) -> ExecutionResult:
        """Execute an already-validated operation (enforcing write approval)."""
        spec = self.registry.get(operation.spec.name)
        if spec is None or spec.handler is None:
            result = ExecutionResult(
                status="REJECTED",
                operation_id=operation.spec.name,
                operation_type=operation.spec.operation_type,
                message="Operation is not available in the registry.",
                error=f"Unregistered operation {operation.spec.name!r}.",
                error_type="UnknownOperationError",
            )
            self._record_audit(
                result,
                instruction=instruction,
                input_files=input_files,
                confirmation_id=confirmation_id,
            )
            return result

        if spec.operation_type == "write":
            if confirmation_id is None:
                raise ConfirmationRequiredError(
                    f"Write operation '{spec.name}' cannot execute without confirmation."
                )
            self.confirmation_manager.assert_approved(confirmation_id)

        path_validator = PathValidator(operation.project_root)
        final_output_path: Path | None = None
        backup_path: Path | None = None
        output_dir = operation.proposed_output_dir

        try:
            if spec.operation_type == "write" and operation.proposed_output is not None:
                backup_manager = BackupManager(
                    operation.project_root,
                    backup_dir_name=self.config.backup_dir_name,
                )
                output_manager = OutputManager(path_validator, backup_manager)
                final_output_path, backup_path = output_manager.resolve_final_target(
                    operation.proposed_output.proposed_path,
                    save_mode=save_mode,
                    custom_filename=custom_output_filename,
                    expected_extensions=spec.file_rule.output_extensions,
                )

            if output_dir is not None:
                output_dir.mkdir(parents=True, exist_ok=True)

            context = ExecutionContext(
                project_root=operation.project_root,
                input_files=operation.resolved_files,
                output_path=final_output_path,
                output_dir=output_dir,
                backup_path=backup_path,
                save_mode=save_mode if spec.operation_type == "write" else None,
            )

            handler_output = spec.handler(context, operation.params)
            if not isinstance(handler_output, dict):
                handler_output = {"result": handler_output}

            output_files = self._collect_output_files(
                handler_output,
                final_output_path,
                path_validator,
            )
            backup_rel = path_validator.to_relative(backup_path) if backup_path else None

            result = ExecutionResult(
                status="SUCCESS",
                operation_id=spec.name,
                operation_type=spec.operation_type,
                message=str(
                    handler_output.get("message")
                    or f"Completed '{spec.name}' successfully."
                ),
                data=handler_output,
                output_files=output_files,
                backup_path=backup_rel,
            )
            logger.info(
                "Executed '%s' (%s) -> SUCCESS (outputs=%s)",
                spec.name,
                spec.operation_type,
                list(output_files),
            )
        except Exception as exc:
            result = ExecutionResult(
                status="FAILED",
                operation_id=spec.name,
                operation_type=spec.operation_type,
                message=f"Operation '{spec.name}' failed safely: {exc}",
                error=str(exc),
                error_type=type(exc).__name__,
            )
            logger.exception("Execution failed for '%s': %s", spec.name, exc)

        self._record_audit(
            result,
            instruction=instruction,
            input_files=input_files,
            confirmation_id=confirmation_id,
        )
        return result

    def _collect_output_files(
        self,
        handler_output: dict[str, Any],
        final_output_path: Path | None,
        path_validator: PathValidator,
    ) -> tuple[str, ...]:
        collected: list[str] = []
        raw_outputs = handler_output.get("output_files")
        if isinstance(raw_outputs, (list, tuple)):
            for item in raw_outputs:
                candidate = Path(item)
                if not candidate.is_absolute():
                    candidate = path_validator.project_root / candidate
                collected.append(path_validator.to_relative(candidate))
        elif final_output_path is not None:
            collected.append(path_validator.to_relative(final_output_path))
        return tuple(collected)

    def _record_audit(
        self,
        result: ExecutionResult,
        *,
        instruction: str,
        input_files: tuple[str, ...],
        confirmation_id: str | None = None,
    ) -> None:
        """Append a structured JSONL audit record to config.history_file."""
        try:
            self.config.logs_dir.mkdir(parents=True, exist_ok=True)
            entry = {
                "timestamp": result.timestamp,
                "instruction": instruction,
                "status": result.status,
                "operation_id": result.operation_id,
                "operation_type": result.operation_type,
                "input_files": list(input_files),
                "output_files": list(result.output_files),
                "backup_path": result.backup_path,
                "confirmation_id": confirmation_id,
                "clarification_question": result.clarification_question,
                "error_type": result.error_type,
                "error": result.error,
            }
            with self.config.history_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.warning("Failed to write execution audit log: %s", exc)
