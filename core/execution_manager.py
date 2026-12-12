"""Workflow orchestration and audit history for DeskPilot."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Callable, Literal

from config import AppConfig, load_config
from core.file_scanner import FileScanner
from core.intent_parser import IntentEnvelope, IntentParser
from core.llm_client import OllamaClient
from core.logger import get_logger
from core.operation_registry import OPERATION_REGISTRY
from core.output_manager import ExecutionResult, OutputManager
from core.validator import ValidatedRequest, Validator
from operations import (
    OperationContext,
    excel_tools,
    file_tools,
    image_tools,
    pdf_tools,
    word_tools,
)
from safety.backup_manager import BackupManager
from safety.confirmation import (
    ConfirmationDecision,
    ConfirmationManager,
    ConfirmationRequest,
    ConfirmationRequiredError,
)
from safety.path_validator import PathValidator


logger = get_logger("execution_manager")

OperationHandler = Callable[[OperationContext, ValidatedRequest], ExecutionResult]

OPERATION_HANDLERS: dict[str, OperationHandler] = {
    # Word (.docx)
    "merge_docx": word_tools.merge_docx,
    "extract_docx_text": word_tools.extract_docx_text,
    "count_docx_stats": word_tools.count_docx_stats,
    "search_docx_text": word_tools.search_docx_text,
    "replace_docx_text": word_tools.replace_docx_text,
    "create_docx": word_tools.create_docx,
    # Excel (.xlsx)
    "read_xlsx": excel_tools.read_xlsx,
    "remove_xlsx_duplicates": excel_tools.remove_xlsx_duplicates,
    "sort_xlsx_rows": excel_tools.sort_xlsx_rows,
    "filter_xlsx_rows": excel_tools.filter_xlsx_rows,
    "modify_xlsx_columns": excel_tools.modify_xlsx_columns,
    "aggregate_xlsx": excel_tools.aggregate_xlsx,
    "format_xlsx_cells": excel_tools.format_xlsx_cells,
    "summarize_xlsx": excel_tools.summarize_xlsx,
    # PDF (.pdf)
    "merge_pdfs": pdf_tools.merge_pdfs,
    "extract_pdf_text": pdf_tools.extract_pdf_text,
    "count_pdf_pages": pdf_tools.count_pdf_pages,
    "split_pdf": pdf_tools.split_pdf,
    "extract_pdf_pages": pdf_tools.extract_pdf_pages,
    "search_pdf_text": pdf_tools.search_pdf_text,
    "images_to_pdf": pdf_tools.images_to_pdf,
    # Images
    "convert_image_format": image_tools.convert_image_format,
    "resize_or_rotate_image": image_tools.resize_or_rotate_image,
    "get_image_dimensions": image_tools.get_image_dimensions,
    "create_thumbnails": image_tools.create_thumbnails,
    # File management
    "list_files": file_tools.list_files,
    "find_files": file_tools.find_files,
    "find_duplicate_files": file_tools.find_duplicate_files,
    "rename_files": file_tools.rename_files,
    "organize_files": file_tools.organize_files,
}


def get_operation_handler(intent: str) -> OperationHandler:
    """Return the static Python handler for an allowlisted operation."""
    handler = OPERATION_HANDLERS.get(intent)
    if handler is None:
        raise KeyError(f"No handler registered for operation {intent!r}.")
    return handler


@dataclass(frozen=True)
class PlannedOperation:
    """Outcome of planning a natural-language instruction before execution."""

    status: Literal["clarification", "ready_read", "awaiting_confirmation"]
    envelope: IntentEnvelope
    clarification_question: str | None = None
    validated_request: ValidatedRequest | None = None
    confirmation_request: ConfirmationRequest | None = None


class ExecutionManager:
    """Coordinates scanning, intent parsing, validation, confirmation, execution, and audit logs."""

    def __init__(
        self,
        project_root: Path,
        *,
        config: AppConfig | None = None,
        llm_client: OllamaClient | None = None,
        intent_parser: IntentParser | None = None,
    ) -> None:
        self.config = config or load_config()
        self.project_root = Path(project_root).resolve(strict=True)
        self.path_validator = PathValidator(
            self.project_root, protected_dir_names=self.config.protected_dir_names
        )
        self.backup_manager = BackupManager(
            self.project_root, backup_dir_name=self.config.backup_dir_name
        )
        self.output_manager = OutputManager(self.path_validator, self.backup_manager)
        self.confirmation_manager = ConfirmationManager()
        self.validator = Validator(self.path_validator)
        self.scanner = FileScanner.from_config(self.project_root, self.config)

        client = llm_client or OllamaClient(self.config)
        self.intent_parser = intent_parser or IntentParser(client, self.config)

    def plan_instruction(self, instruction: str) -> PlannedOperation:
        """Scan metadata, parse intent via Ollama, and validate against safety rules."""
        metadata = self.scanner.scan()
        envelope = self.intent_parser.parse(instruction, metadata)

        if envelope.clarification_needed:
            return PlannedOperation(
                status="clarification",
                envelope=envelope,
                clarification_question=envelope.clarification_question,
            )

        validated = self.validator.validate(envelope)
        if validated.operation_type == "read":
            return PlannedOperation(
                status="ready_read",
                envelope=envelope,
                validated_request=validated,
            )

        conf_req = self.confirmation_manager.build_request(
            intent=validated.intent,
            description=validated.description,
            source_files=list(validated.input_files),
            proposed_outputs=list(validated.proposed_outputs),
            parameters=validated.parameters.model_dump(),
        )
        return PlannedOperation(
            status="awaiting_confirmation",
            envelope=envelope,
            validated_request=validated,
            confirmation_request=conf_req,
        )

    def execute_read(
        self,
        validated: ValidatedRequest,
        *,
        instruction: str = "",
    ) -> ExecutionResult:
        """Execute a validated read-only operation directly."""
        if validated.operation_type != "read":
            raise ConfirmationRequiredError(
                f"Operation '{validated.intent}' is a write operation and requires confirmation."
            )
        ctx = OperationContext(
            project_root=self.project_root,
            path_validator=self.path_validator,
            output_manager=self.output_manager,
            backup_manager=self.backup_manager,
        )
        handler = get_operation_handler(validated.intent)
        result = handler(ctx, validated)
        self._record_history(instruction=instruction, result=result)
        return result

    def execute_write(
        self,
        validated: ValidatedRequest,
        confirmation_request: ConfirmationRequest,
        decision: ConfirmationDecision | None,
        *,
        instruction: str = "",
    ) -> ExecutionResult:
        """Execute a validated write operation after verifying user confirmation."""
        verified = self.confirmation_manager.verify_decision(confirmation_request, decision)
        ctx = OperationContext(
            project_root=self.project_root,
            path_validator=self.path_validator,
            output_manager=self.output_manager,
            backup_manager=self.backup_manager,
            decision=verified,
        )
        handler = get_operation_handler(validated.intent)
        result = handler(ctx, validated)
        self._record_history(instruction=instruction, result=result)
        return result

    def _record_history(self, *, instruction: str, result: ExecutionResult) -> None:
        """Append a structured JSONL audit record and log summary."""
        logger.info(
            "Executed %s [%s] success=%s: %s",
            result.intent,
            result.operation_type,
            result.success,
            result.summary,
        )
        try:
            self.config.ensure_directories()
            record = {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "instruction": instruction,
                "intent": result.intent,
                "operation_type": result.operation_type,
                "success": result.success,
                "summary": result.summary,
                "output_paths": [str(p) for p in result.output_paths],
                "backup_paths": [str(p) for p in result.backup_paths],
            }
            with Path(self.config.history_file).open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
        except OSError as exc:
            logger.warning("Could not write history entry: %s", exc)


def verify_registry_coverage() -> set[str]:
    """Return any allowlisted operation names missing a registered Python handler."""
    return set(OPERATION_REGISTRY.keys()) - set(OPERATION_HANDLERS.keys())
