"""Strict per-operation parameter & path validation for DeskPilot."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core.intent_parser import (
    DisallowedOperationError,
    IntentEnvelope,
    IntentValidationError,
)
from core.operation_registry import get_operation_spec
from safety.path_validator import PathValidationError, PathValidator


# ---------------------------------------------------------------------------
# Strict Per-Operation Parameter Schemas (extra="forbid")
# ---------------------------------------------------------------------------


class StrictParamModel(BaseModel):
    """Base Pydantic model forbidding unknown parameter keys."""

    model_config = ConfigDict(extra="forbid")


class MergeDocxParams(StrictParamModel):
    output_filename: str = Field(default="merged.docx", min_length=1)


class ExtractDocxTextParams(StrictParamModel):
    include_tables: bool = True


class EmptyParams(StrictParamModel):
    pass


class SearchTextParams(StrictParamModel):
    query: str = Field(..., min_length=1)
    case_sensitive: bool = False


class ReplaceDocxTextParams(StrictParamModel):
    find_text: str = Field(..., min_length=1)
    replace_text: str = ""
    output_filename: str | None = None


class CreateDocxParams(StrictParamModel):
    title: str | None = None
    content: str = ""
    output_filename: str = Field(default="document.docx", min_length=1)


class ReadXlsxParams(StrictParamModel):
    sheet_name: str | None = None
    max_rows: int = Field(default=50, ge=1, le=5000)


class RemoveXlsxDuplicatesParams(StrictParamModel):
    sheet_name: str | None = None
    subset_columns: list[str] | None = None
    output_filename: str | None = None


class SortXlsxRowsParams(StrictParamModel):
    column: str = Field(..., min_length=1)
    ascending: bool = True
    sheet_name: str | None = None
    output_filename: str | None = None


class FilterXlsxRowsParams(StrictParamModel):
    column: str = Field(..., min_length=1)
    operator: Literal["eq", "ne", "gt", "gte", "lt", "lte", "contains"] = "eq"
    value: Any
    sheet_name: str | None = None


class ModifyXlsxColumnsParams(StrictParamModel):
    action: Literal["add", "remove"]
    column_name: str = Field(..., min_length=1)
    default_value: Any = ""
    sheet_name: str | None = None
    output_filename: str | None = None


class AggregateXlsxParams(StrictParamModel):
    column: str = Field(..., min_length=1)
    metrics: list[Literal["sum", "avg", "min", "max"]] = Field(
        default_factory=lambda: ["sum", "avg", "min", "max"]
    )
    sheet_name: str | None = None


class FormatXlsxCellsParams(StrictParamModel):
    bold_header: bool = True
    auto_width: bool = True
    fill_color: str | None = None
    sheet_name: str | None = None
    output_filename: str | None = None


class SummarizeXlsxParams(StrictParamModel):
    sheet_name: str | None = None


class MergePdfsParams(StrictParamModel):
    output_filename: str = Field(default="merged.pdf", min_length=1)


class ExtractPdfTextParams(StrictParamModel):
    pages: list[int] | None = None


class SplitPdfParams(StrictParamModel):
    output_dir: str = Field(default="split_pages", min_length=1)
    prefix: str = Field(default="page", min_length=1)


class ExtractPdfPagesParams(StrictParamModel):
    pages: list[int] = Field(..., min_length=1)
    output_filename: str = Field(default="selected_pages.pdf", min_length=1)


class ImagesToPdfParams(StrictParamModel):
    output_filename: str = Field(default="images_combined.pdf", min_length=1)


class ConvertImageFormatParams(StrictParamModel):
    target_format: Literal["png", "jpg", "jpeg", "webp", "bmp", "tiff"]
    output_dir: str | None = None


class ResizeOrRotateImageParams(StrictParamModel):
    width: int | None = Field(default=None, ge=1, le=20000)
    height: int | None = Field(default=None, ge=1, le=20000)
    angle: float | None = None
    output_filename: str | None = None


class CreateThumbnailsParams(StrictParamModel):
    max_size: int = Field(default=256, ge=16, le=4096)
    output_dir: str = Field(default="thumbnails", min_length=1)


class ListFilesParams(StrictParamModel):
    subpath: str = ""
    recursive: bool = False


class FindFilesParams(StrictParamModel):
    pattern: str | None = None
    extension: str | None = None
    subpath: str = ""


class FindDuplicateFilesParams(StrictParamModel):
    subpath: str = ""
    recursive: bool = True


class RenameFilesParams(StrictParamModel):
    new_names: list[str] | None = None
    prefix: str = ""
    suffix: str = ""
    find_text: str | None = None
    replace_text: str = ""


class OrganizeFilesParams(StrictParamModel):
    strategy: Literal["by_extension", "by_date"] = "by_extension"
    subpath: str = ""


# ---------------------------------------------------------------------------
# File Validation Rules & Operation Schema Mapping
# ---------------------------------------------------------------------------

_DOCX_EXTS = frozenset({".docx"})
_XLSX_EXTS = frozenset({".xlsx"})
_PDF_EXTS = frozenset({".pdf"})
_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"})


@dataclass(frozen=True)
class FileValidationRule:
    """File-count and extension constraints for an operation."""

    min_files: int = 0
    max_files: int | None = None
    allowed_extensions: frozenset[str] | None = None
    default_output_ext: str | None = None


@dataclass(frozen=True)
class OperationValidationSpec:
    """Pairs a parameter Pydantic model with file validation rules."""

    param_model: type[BaseModel]
    file_rule: FileValidationRule


OPERATION_VALIDATION_SPECS: dict[str, OperationValidationSpec] = {
    # Word
    "merge_docx": OperationValidationSpec(
        MergeDocxParams, FileValidationRule(min_files=2, allowed_extensions=_DOCX_EXTS, default_output_ext=".docx")
    ),
    "extract_docx_text": OperationValidationSpec(
        ExtractDocxTextParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_DOCX_EXTS)
    ),
    "count_docx_stats": OperationValidationSpec(
        EmptyParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_DOCX_EXTS)
    ),
    "search_docx_text": OperationValidationSpec(
        SearchTextParams, FileValidationRule(min_files=1, allowed_extensions=_DOCX_EXTS)
    ),
    "replace_docx_text": OperationValidationSpec(
        ReplaceDocxTextParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_DOCX_EXTS, default_output_ext=".docx")
    ),
    "create_docx": OperationValidationSpec(
        CreateDocxParams, FileValidationRule(min_files=0, max_files=1, allowed_extensions=frozenset({".txt"}), default_output_ext=".docx")
    ),
    # Excel
    "read_xlsx": OperationValidationSpec(
        ReadXlsxParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_XLSX_EXTS)
    ),
    "remove_xlsx_duplicates": OperationValidationSpec(
        RemoveXlsxDuplicatesParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_XLSX_EXTS, default_output_ext=".xlsx")
    ),
    "sort_xlsx_rows": OperationValidationSpec(
        SortXlsxRowsParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_XLSX_EXTS, default_output_ext=".xlsx")
    ),
    "filter_xlsx_rows": OperationValidationSpec(
        FilterXlsxRowsParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_XLSX_EXTS)
    ),
    "modify_xlsx_columns": OperationValidationSpec(
        ModifyXlsxColumnsParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_XLSX_EXTS, default_output_ext=".xlsx")
    ),
    "aggregate_xlsx": OperationValidationSpec(
        AggregateXlsxParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_XLSX_EXTS)
    ),
    "format_xlsx_cells": OperationValidationSpec(
        FormatXlsxCellsParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_XLSX_EXTS, default_output_ext=".xlsx")
    ),
    "summarize_xlsx": OperationValidationSpec(
        SummarizeXlsxParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_XLSX_EXTS)
    ),
    # PDF
    "merge_pdfs": OperationValidationSpec(
        MergePdfsParams, FileValidationRule(min_files=2, allowed_extensions=_PDF_EXTS, default_output_ext=".pdf")
    ),
    "extract_pdf_text": OperationValidationSpec(
        ExtractPdfTextParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_PDF_EXTS)
    ),
    "count_pdf_pages": OperationValidationSpec(
        EmptyParams, FileValidationRule(min_files=1, allowed_extensions=_PDF_EXTS)
    ),
    "split_pdf": OperationValidationSpec(
        SplitPdfParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_PDF_EXTS)
    ),
    "extract_pdf_pages": OperationValidationSpec(
        ExtractPdfPagesParams, FileValidationRule(min_files=1, max_files=1, allowed_extensions=_PDF_EXTS, default_output_ext=".pdf")
    ),
    "search_pdf_text": OperationValidationSpec(
        SearchTextParams, FileValidationRule(min_files=1, allowed_extensions=_PDF_EXTS)
    ),
    "images_to_pdf": OperationValidationSpec(
        ImagesToPdfParams, FileValidationRule(min_files=1, allowed_extensions=_IMAGE_EXTS, default_output_ext=".pdf")
    ),
    # Images
    "convert_image_format": OperationValidationSpec(
        ConvertImageFormatParams, FileValidationRule(min_files=1, allowed_extensions=_IMAGE_EXTS)
    ),
    "resize_or_rotate_image": OperationValidationSpec(
        ResizeOrRotateImageParams, FileValidationRule(min_files=1, allowed_extensions=_IMAGE_EXTS)
    ),
    "get_image_dimensions": OperationValidationSpec(
        EmptyParams, FileValidationRule(min_files=1, allowed_extensions=_IMAGE_EXTS)
    ),
    "create_thumbnails": OperationValidationSpec(
        CreateThumbnailsParams, FileValidationRule(min_files=1, allowed_extensions=_IMAGE_EXTS)
    ),
    # File management
    "list_files": OperationValidationSpec(ListFilesParams, FileValidationRule(min_files=0, max_files=0)),
    "find_files": OperationValidationSpec(FindFilesParams, FileValidationRule(min_files=0, max_files=0)),
    "find_duplicate_files": OperationValidationSpec(FindDuplicateFilesParams, FileValidationRule(min_files=0, max_files=0)),
    "rename_files": OperationValidationSpec(RenameFilesParams, FileValidationRule(min_files=1)),
    "organize_files": OperationValidationSpec(OrganizeFilesParams, FileValidationRule(min_files=0)),
}


@dataclass(frozen=True)
class ValidatedRequest:
    """Fully validated, path-sandboxed operation request ready for execution or confirmation."""

    intent: str
    operation_type: Literal["read", "write"]
    description: str
    input_files: tuple[Path, ...]
    proposed_outputs: tuple[Path, ...]
    output_dir: Path | None
    subpath: Path | None
    parameters: BaseModel
    requires_confirmation: bool


class Validator:
    """Validates IntentEnvelope against operation schemas and PathValidator."""

    def __init__(self, path_validator: PathValidator) -> None:
        self.path_validator = path_validator

    def validate(self, envelope: IntentEnvelope) -> ValidatedRequest:
        """Validate files, parameters, and output paths for an IntentEnvelope."""
        if envelope.clarification_needed:
            raise IntentValidationError(
                "Cannot validate an intent that still requires user clarification."
            )
        if not envelope.intent:
            raise IntentValidationError("Intent must not be empty.")

        spec = get_operation_spec(envelope.intent)
        if spec is None:
            raise DisallowedOperationError(
                f"Operation {envelope.intent!r} is not in the DeskPilot allowlist."
            )
        val_spec = OPERATION_VALIDATION_SPECS.get(spec.name)
        if val_spec is None:
            raise DisallowedOperationError(
                f"No validation specification registered for {spec.name!r}."
            )

        raw_files = list(envelope.files)
        raw_params = dict(envelope.parameters)

        # Local models often pick convert_image_format with target_format="pdf"
        # instead of images_to_pdf when converting images into a PDF.
        if (
            spec.name == "convert_image_format"
            and str(raw_params.get("target_format", "")).strip().lower() == "pdf"
        ):
            pdf_spec = get_operation_spec("images_to_pdf")
            pdf_val_spec = OPERATION_VALIDATION_SPECS.get("images_to_pdf")
            if pdf_spec is not None and pdf_val_spec is not None:
                spec = pdf_spec
                val_spec = pdf_val_spec
                out_name = raw_params.get("output_filename")
                if not out_name and str(raw_params.get("output_dir", "")).strip().lower().endswith(".pdf"):
                    out_name = str(raw_params["output_dir"]).strip()
                raw_params = {"output_filename": out_name} if out_name else {}

        rule = val_spec.file_rule

        # Directory-level operations (max_files == 0) operate on the workspace/subpath;
        # small local models often echo workspace files into `files`, which we safely ignore
        # after validate_intent_payload has already checked them for path safety.
        if rule.max_files == 0 and raw_files:
            raw_files = []

        # Local models often place the target .docx name in `files` for create_docx
        # instead of `parameters["output_filename"]`.
        if (
            spec.name == "create_docx"
            and len(raw_files) == 1
            and raw_files[0].strip().lower().endswith(".docx")
        ):
            target_name = raw_files.pop(0).strip()
            if not raw_params.get("output_filename"):
                raw_params["output_filename"] = target_name

        file_count = len(raw_files)
        if file_count < rule.min_files:
            raise IntentValidationError(
                f"Operation '{spec.name}' requires at least {rule.min_files} file(s), got {file_count}."
            )
        if rule.max_files is not None and file_count > rule.max_files:
            raise IntentValidationError(
                f"Operation '{spec.name}' accepts at most {rule.max_files} file(s), got {file_count}."
            )

        try:
            validated_inputs = tuple(
                self.path_validator.validate_input_file(
                    raw_path, allowed_extensions=rule.allowed_extensions
                )
                for raw_path in raw_files
            )
        except PathValidationError as exc:
            raise IntentValidationError(str(exc)) from exc

        # Small local models often emit `null` for optional parameters that have non-None defaults.
        for key in list(raw_params.keys()):
            if raw_params[key] is None:
                field_info = val_spec.param_model.model_fields.get(key)
                if field_info is not None and not field_info.is_required() and field_info.default is not None:
                    raw_params.pop(key)

        try:
            params_obj = val_spec.param_model.model_validate(raw_params)
        except ValidationError as exc:
            raise IntentValidationError(
                f"Invalid parameters for '{spec.name}': {exc}"
            ) from exc

        proposed_outputs, output_dir, subpath = self._resolve_param_paths(
            spec.name, rule, params_obj, validated_inputs
        )

        return ValidatedRequest(
            intent=spec.name,
            operation_type=spec.operation_type,
            description=spec.description,
            input_files=validated_inputs,
            proposed_outputs=proposed_outputs,
            output_dir=output_dir,
            subpath=subpath,
            parameters=params_obj,
            requires_confirmation=(spec.operation_type == "write"),
        )

    def _resolve_param_paths(
        self,
        intent: str,
        rule: FileValidationRule,
        params_obj: BaseModel,
        validated_inputs: tuple[Path, ...],
    ) -> tuple[tuple[Path, ...], Path | None, Path | None]:
        """Validate and compute any output_filename, output_dir, and subpath parameters."""
        proposed_outputs: list[Path] = []
        output_dir: Path | None = None
        subpath: Path | None = None

        try:
            if hasattr(params_obj, "subpath"):
                raw_sub = getattr(params_obj, "subpath") or ""
                subpath = self.path_validator.validate_directory(raw_sub, must_exist=True)

            if hasattr(params_obj, "output_dir"):
                raw_out_dir = getattr(params_obj, "output_dir")
                if raw_out_dir:
                    output_dir = self.path_validator.validate_directory(
                        raw_out_dir, must_exist=False
                    )

            if hasattr(params_obj, "output_filename"):
                raw_out = getattr(params_obj, "output_filename")
                if raw_out:
                    allowed_ext = (
                        frozenset({rule.default_output_ext}) if rule.default_output_ext else None
                    )
                    proposed_outputs.append(
                        self.path_validator.validate_output_path(
                            raw_out, allowed_extensions=allowed_ext
                        )
                    )
                elif validated_inputs:
                    first = validated_inputs[0]
                    default_name = f"{first.stem}_updated{first.suffix}"
                    proposed_outputs.append(first.with_name(default_name))

            if intent == "rename_files" and hasattr(params_obj, "new_names"):
                new_names = getattr(params_obj, "new_names")
                if new_names is not None:
                    if len(new_names) != len(validated_inputs):
                        raise IntentValidationError(
                            "rename_files 'new_names' length must match 'files' length."
                        )
                    for src, new_name in zip(validated_inputs, new_names):
                        rel_target = (src.parent / new_name).relative_to(
                            self.path_validator.project_root
                        )
                        proposed_outputs.append(
                            self.path_validator.validate_output_path(rel_target.as_posix())
                        )
        except PathValidationError as exc:
            raise IntentValidationError(str(exc)) from exc

        return tuple(proposed_outputs), output_dir, subpath
