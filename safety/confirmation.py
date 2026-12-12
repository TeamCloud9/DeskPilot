"""Write-operation confirmation gate for DeskPilot."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
import uuid


SaveMode = Literal["new_file", "overwrite_with_backup", "custom_name"]


class ConfirmationRequiredError(PermissionError):
    """Raised when a write operation is attempted without explicit user approval."""


@dataclass(frozen=True)
class ConfirmationRequest:
    """Structured preview presented to the user before any write operation executes."""

    request_id: str
    intent: str
    description: str
    operation_type: Literal["write"]
    source_files: tuple[Path, ...]
    proposed_outputs: tuple[Path, ...]
    collisions: tuple[Path, ...]
    parameters: dict[str, Any] = field(default_factory=dict)
    save_mode_options: tuple[SaveMode, ...] = (
        "new_file",
        "overwrite_with_backup",
        "custom_name",
    )


@dataclass(frozen=True)
class ConfirmationDecision:
    """User's explicit approval or cancellation decision for a ConfirmationRequest."""

    request_id: str
    approved: bool
    save_mode: SaveMode = "new_file"
    custom_output_name: str | None = None


class ConfirmationManager:
    """Builds confirmation payloads and verifies explicit approval tokens."""

    def build_request(
        self,
        *,
        intent: str,
        description: str,
        source_files: list[Path],
        proposed_outputs: list[Path],
        parameters: dict[str, Any] | None = None,
    ) -> ConfirmationRequest:
        """Create a ConfirmationRequest with collision detection for proposed outputs."""
        collisions = tuple(path for path in proposed_outputs if path.exists())
        return ConfirmationRequest(
            request_id=uuid.uuid4().hex,
            intent=intent,
            description=description,
            operation_type="write",
            source_files=tuple(source_files),
            proposed_outputs=tuple(proposed_outputs),
            collisions=collisions,
            parameters=dict(parameters or {}),
        )

    def verify_decision(
        self,
        request: ConfirmationRequest,
        decision: ConfirmationDecision | None,
    ) -> ConfirmationDecision:
        """Ensure an explicit, matching approval decision exists before writing to disk."""
        if decision is None:
            raise ConfirmationRequiredError(
                f"Write operation '{request.intent}' requires explicit user confirmation."
            )
        if decision.request_id != request.request_id:
            raise ConfirmationRequiredError(
                "Confirmation decision ID does not match the pending request."
            )
        if not decision.approved:
            raise ConfirmationRequiredError(
                f"Write operation '{request.intent}' was cancelled by the user."
            )
        if decision.save_mode == "custom_name" and not (decision.custom_output_name or "").strip():
            raise ConfirmationRequiredError(
                "Custom output filename must be provided when save_mode is 'custom_name'."
            )
        return decision
