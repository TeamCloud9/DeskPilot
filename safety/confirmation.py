"""Explicit write-operation confirmation manager for DeskPilot."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from core.output_manager import SaveMode
from core.validator import ValidatedOperation
from safety.path_validator import PathValidator


ConfirmationState = Literal["PENDING", "APPROVED", "REJECTED"]


class ConfirmationError(RuntimeError):
    """Raised when confirmation state is missing, invalid, or already resolved."""


class ConfirmationRequiredError(PermissionError):
    """Raised if a write operation attempts to run without explicit user approval."""


@dataclass(frozen=True)
class PendingConfirmation:
    """Represents a validated write operation awaiting explicit user approval."""

    confirmation_id: str
    operation: ValidatedOperation
    operation_id: str
    description: str
    input_files: tuple[str, ...]
    proposed_output: str | None
    collision_safe_output: str | None
    target_exists: bool
    available_save_modes: tuple[SaveMode, ...]
    state: ConfirmationState
    created_at: str


@dataclass(frozen=True)
class ConfirmationDecision:
    """Immutable user decision resolving a pending write confirmation."""

    confirmation_id: str
    approved: bool
    save_mode: SaveMode = "collision_safe"
    custom_output_filename: str | None = None
    reason: str | None = None
    decided_at: str = ""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ConfirmationManager:
    """Manages pending write confirmations and enforces explicit approval before writes."""

    def __init__(self) -> None:
        self._records: dict[str, PendingConfirmation] = {}
        self._decisions: dict[str, ConfirmationDecision] = {}

    def create_pending(self, operation: ValidatedOperation) -> PendingConfirmation:
        """Put a validated write operation into PENDING confirmation state."""
        if operation.spec.operation_type != "write":
            raise ConfirmationError(
                f"Only 'write' operations enter confirmation; got '{operation.spec.operation_type}'."
            )

        path_validator = PathValidator(operation.project_root)
        rel_inputs = tuple(path_validator.to_relative(p) for p in operation.resolved_files)

        proposed_rel: str | None = None
        collision_safe_rel: str | None = None
        target_exists = False

        if operation.proposed_output is not None:
            proposed_rel = path_validator.to_relative(operation.proposed_output.proposed_path)
            collision_safe_rel = path_validator.to_relative(
                operation.proposed_output.collision_safe_path
            )
            target_exists = operation.proposed_output.exists
        elif operation.proposed_output_dir is not None:
            proposed_rel = path_validator.to_relative(operation.proposed_output_dir)
            collision_safe_rel = proposed_rel
            target_exists = operation.proposed_output_dir.exists()

        confirmation_id = uuid4().hex
        record = PendingConfirmation(
            confirmation_id=confirmation_id,
            operation=operation,
            operation_id=operation.spec.name,
            description=operation.spec.description,
            input_files=rel_inputs,
            proposed_output=proposed_rel,
            collision_safe_output=collision_safe_rel,
            target_exists=target_exists,
            available_save_modes=("collision_safe", "overwrite", "custom"),
            state="PENDING",
            created_at=_utc_now_iso(),
        )
        self._records[confirmation_id] = record
        return record

    def get_pending(self, confirmation_id: str) -> PendingConfirmation | None:
        """Retrieve a confirmation record by ID."""
        return self._records.get(confirmation_id)

    def list_pending(self) -> list[PendingConfirmation]:
        """Return all currently unresolved confirmation requests."""
        return [rec for rec in self._records.values() if rec.state == "PENDING"]

    def approve(
        self,
        confirmation_id: str,
        *,
        save_mode: SaveMode = "collision_safe",
        custom_output_filename: str | None = None,
    ) -> tuple[PendingConfirmation, ConfirmationDecision]:
        """Explicitly approve a pending write confirmation."""
        record = self._require_pending_record(confirmation_id)
        if save_mode == "custom":
            if not custom_output_filename or not custom_output_filename.strip():
                raise ConfirmationError(
                    "custom_output_filename must be provided when save_mode is 'custom'."
                )
            path_validator = PathValidator(record.operation.project_root)
            path_validator.validate_output_filename(
                custom_output_filename,
                expected_extensions=record.operation.spec.file_rule.output_extensions,
            )

        updated = replace(record, state="APPROVED")
        decision = ConfirmationDecision(
            confirmation_id=confirmation_id,
            approved=True,
            save_mode=save_mode,
            custom_output_filename=custom_output_filename,
            decided_at=_utc_now_iso(),
        )
        self._records[confirmation_id] = updated
        self._decisions[confirmation_id] = decision
        return updated, decision

    def reject(
        self,
        confirmation_id: str,
        *,
        reason: str | None = None,
    ) -> tuple[PendingConfirmation, ConfirmationDecision]:
        """Reject/cancel a pending write confirmation."""
        record = self._require_pending_record(confirmation_id)
        updated = replace(record, state="REJECTED")
        decision = ConfirmationDecision(
            confirmation_id=confirmation_id,
            approved=False,
            reason=reason or "Cancelled by user.",
            decided_at=_utc_now_iso(),
        )
        self._records[confirmation_id] = updated
        self._decisions[confirmation_id] = decision
        return updated, decision

    def assert_approved(self, confirmation_id: str) -> tuple[PendingConfirmation, ConfirmationDecision]:
        """Verify that a write confirmation was explicitly approved and not rejected."""
        record = self._records.get(confirmation_id)
        decision = self._decisions.get(confirmation_id)
        if record is None or decision is None:
            raise ConfirmationRequiredError(
                f"Write confirmation '{confirmation_id}' has not been approved."
            )
        if record.state != "APPROVED" or not decision.approved:
            raise ConfirmationRequiredError(
                f"Write confirmation '{confirmation_id}' is in state '{record.state}'."
            )
        return record, decision

    def _require_pending_record(self, confirmation_id: str) -> PendingConfirmation:
        record = self._records.get(confirmation_id)
        if record is None:
            raise ConfirmationError(f"Unknown confirmation ID: {confirmation_id!r}.")
        if record.state != "PENDING":
            raise ConfirmationError(
                f"Confirmation {confirmation_id!r} is already resolved ({record.state})."
            )
        return record
