"""Explicit static allowlist and operation registry for DeskPilot.

Maps every approved operation ID to:
- its immutable read/write classification,
- its strict Pydantic parameter schema,
- its file-level validation rules, and
- a predefined Python handler function (never dynamically imported or eval'd).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


OperationCategory = Literal["word", "excel", "pdf", "image", "file"]
OperationType = Literal["read", "write"]
OperationHandler = Callable[[Any, BaseModel], dict[str, Any]]

IMAGE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"})
DOCX_EXTENSIONS: frozenset[str] = frozenset({".docx"})
XLSX_EXTENSIONS: frozenset[str] = frozenset({".xlsx"})
PDF_EXTENSIONS: frozenset[str] = frozenset({".pdf"})


class ToolHandlerNotImplementedError(NotImplementedError):
    """Raised by placeholder handlers before concrete file tools are wired in."""


# ---------------------------------------------------------------------------
# Strict Per-Operation Parameter Schemas
# ---------------------------------------------------------------------------


class _StrictParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmptyParams(_StrictParams):
    pass


class OutputFileParams(_StrictParams):
    output_filename: str = Field(..., min_length=1)


class MergeDocxParams(_StrictParams):
    output_filename: str = Field(default="merged.docx", min_length=1)


class ExtractDocxTextParams(_StrictParams):
    include_tables: bool = True


class SearchTextParams(_StrictParams):
    query: str = Field(..., min_length=1)
    case_sensitive: bool = False


class ReplaceDocxTextParams(_StrictParams):
    find_text: str = Field(..., min_length=1)
    replace_text: str
    output_filename: str | None = Field(default=None, min_length=1)


class CreateDocxParams(_StrictParams):
    output_filename: str = Field(default="document.docx", min_length=1)
    content: str = Field(..., min_length=1)
    title: str | None = None


class ReadXlsxParams(_StrictParams):
    sheet_name: str | None = None
    max_rows: int = Field(default=100, gt=0, le=10000)


class RemoveXlsxDuplicatesParams(_StrictParams):
    sheet_name: str | None = None
    subset_columns: list[str] | None = None
    output_filename: str | None = Field(default=None, min_length=1)


class SortXlsxRowsParams(_StrictParams):
    column: str = Field(..., min_length=1)
    ascending: bool = True
    sheet_name: str | None = None
    output_filename: str | None = Field(default=None, min_length=1)


class FilterXlsxRowsParams(_StrictParams):
    column: str = Field(..., min_length=1)
    operator: Literal["eq", "ne", "gt", "lt", "gte", "lte", "contains"] = "eq"
    value: str | int | float | bool
    sheet_name: str | None = None


class ModifyXlsxColumnsParams(_StrictParams):
    action: Literal["add", "remove"]
    column_name: str = Field(..., min_length=1)
    default_value: str | int | float | bool | None = ""
    sheet_name: str | None = None
    output_filename: str | None = Field(default=None, min_length=1)


class AggregateXlsxParams(_StrictParams):
    column: str = Field(..., min_length=1)
    metrics: list[Literal["sum", "avg", "min", "max"]] = Field(
        default_factory=lambda: ["sum", "avg", "min", "max"],
        min_length=1,
    )
    sheet_name: str | None = None


class FormatXlsxCellsParams(_StrictParams):
    bold_header: bool = True
    auto_width: bool = True
    fill_color: str | None = None
    sheet_name: str | None = None
    output_filename: str | None = Field(default=None, min_length=1)


class SummarizeXlsxParams(_StrictParams):
    sheet_name: str | None = None


class MergePdfsParams(_StrictParams):
    output_filename: str = Field(default="merged.pdf", min_length=1)


class ExtractPdfTextParams(_StrictParams):
    pages: list[int] | None = None

    @field_validator("pages")
    @classmethod
    def _validate_pages(cls, value: list[int] | None) -> list[int] | None:
        if value is not None:
            if not value:
                raise ValueError("pages list must not be empty when provided.")
            if any(page < 1 for page in value):
                raise ValueError("PDF page numbers must be >= 1.")
        return value


class SplitPdfParams(_StrictParams):
    output_dir: str = Field(default="split_pages", min_length=1)
    prefix: str = Field(default="page", min_length=1)


class ExtractPdfPagesParams(_StrictParams):
    pages: list[int] = Field(..., min_length=1)
    output_filename: str = Field(default="extracted_pages.pdf", min_length=1)

    @field_validator("pages")
    @classmethod
    def _validate_pages(cls, value: list[int]) -> list[int]:
        if any(page < 1 for page in value):
            raise ValueError("PDF page numbers must be >= 1.")
        return value


class ImagesToPdfParams(_StrictParams):
    output_filename: str = Field(default="images_combined.pdf", min_length=1)


class ConvertImageFormatParams(_StrictParams):
    target_format: Literal["png", "jpg", "jpeg", "webp", "bmp", "tiff"]
    output_dir: str | None = Field(default=None, min_length=1)

    @field_validator("target_format", mode="before")
    @classmethod
    def _normalize_format(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower().lstrip(".")
        return value


class ResizeOrRotateImageParams(_StrictParams):
    width: int | None = Field(default=None, gt=0, le=20000)
    height: int | None = Field(default=None, gt=0, le=20000)
    angle: float | None = Field(default=None, ge=-360.0, le=360.0)
    output_filename: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _require_transformation(self) -> ResizeOrRotateImageParams:
        if self.width is None and self.height is None and self.angle is None:
            raise ValueError("Specify at least one of 'width', 'height', or 'angle'.")
        return self


class CreateThumbnailsParams(_StrictParams):
    max_size: int = Field(default=256, gt=0, le=4096)
    output_dir: str = Field(default="thumbnails", min_length=1)


class ListFilesParams(_StrictParams):
    subpath: str = ""
    recursive: bool = False


class FindFilesParams(_StrictParams):
    extension: str | None = None
    pattern: str | None = None
    subpath: str = ""
    recursive: bool = True

    @model_validator(mode="after")
    def _require_filter(self) -> FindFilesParams:
        if not (self.extension or self.pattern):
            raise ValueError("Provide 'extension' or 'pattern' to find files.")
        return self


class FindDuplicateFilesParams(_StrictParams):
    subpath: str = ""
    recursive: bool = True


class RenameFilesParams(_StrictParams):
    prefix: str = ""
    suffix: str = ""
    find_text: str | None = None
    replace_text: str | None = None
    new_names: list[str] | None = None

    @model_validator(mode="after")
    def _require_rename_rule(self) -> RenameFilesParams:
        has_affix = bool(self.prefix or self.suffix)
        has_replace = bool(self.find_text)
        has_explicit = bool(self.new_names)
        if not (has_affix or has_replace or has_explicit):
            raise ValueError(
                "Provide 'prefix', 'suffix', 'find_text', or 'new_names' to rename files."
            )
        return self


class OrganizeFilesParams(_StrictParams):
    strategy: Literal["by_extension", "by_date"] = "by_extension"
    subpath: str = ""


# ---------------------------------------------------------------------------
# Predefined Placeholder Handlers (Static Dispatch — Never Dynamic Imports)
# ---------------------------------------------------------------------------


def _make_pending_handler(operation_id: str) -> OperationHandler:
    """Create a static placeholder handler for an approved operation ID."""

    def _pending_handler(context: Any, params: BaseModel) -> dict[str, Any]:
        raise ToolHandlerNotImplementedError(
            f"Operation '{operation_id}' is validated and approved, "
            "but deterministic file tools are scheduled for a later phase."
        )

    _pending_handler.__name__ = f"pending_{operation_id}"
    return _pending_handler


@dataclass(frozen=True)
class FileRule:
    """File count, extension, existence, and output-naming rules for an operation."""

    min_files: int = 0
    max_files: int | None = None
    allowed_extensions: frozenset[str] | None = None
    must_exist: bool = True
    output_field: str | None = None
    output_dir_field: str | None = None
    output_extensions: frozenset[str] | None = None
    default_output_filename: str | None = None


@dataclass(frozen=True)
class OperationSpec:
    """Declarative specification for an allowlisted DeskPilot operation."""

    name: str
    category: OperationCategory
    operation_type: OperationType
    description: str
    parameter_hints: str = ""
    param_schema: type[BaseModel] = EmptyParams
    file_rule: FileRule = FileRule()
    handler: OperationHandler | None = None

    def __post_init__(self) -> None:
        if self.handler is None:
            object.__setattr__(self, "handler", _make_pending_handler(self.name))


APPROVED_OPERATIONS: tuple[OperationSpec, ...] = (
    # Word (.docx)
    OperationSpec(
        name="merge_docx",
        category="word",
        operation_type="write",
        description="Merge multiple Word (.docx) documents into one document.",
        parameter_hints='{"output_filename": "merged.docx"}',
        param_schema=MergeDocxParams,
        file_rule=FileRule(
            min_files=2,
            allowed_extensions=DOCX_EXTENSIONS,
            output_field="output_filename",
            output_extensions=DOCX_EXTENSIONS,
            default_output_filename="merged.docx",
        ),
    ),
    OperationSpec(
        name="extract_docx_text",
        category="word",
        operation_type="read",
        description="Extract readable text from a Word (.docx) document.",
        parameter_hints='{"include_tables": true}',
        param_schema=ExtractDocxTextParams,
        file_rule=FileRule(min_files=1, max_files=1, allowed_extensions=DOCX_EXTENSIONS),
    ),
    OperationSpec(
        name="count_docx_stats",
        category="word",
        operation_type="read",
        description="Count words and paragraphs in a Word (.docx) document.",
        param_schema=EmptyParams,
        file_rule=FileRule(min_files=1, max_files=1, allowed_extensions=DOCX_EXTENSIONS),
    ),
    OperationSpec(
        name="search_docx_text",
        category="word",
        operation_type="read",
        description="Search for specific text inside Word (.docx) document(s).",
        parameter_hints='{"query": "search term", "case_sensitive": false}',
        param_schema=SearchTextParams,
        file_rule=FileRule(min_files=1, allowed_extensions=DOCX_EXTENSIONS),
    ),
    OperationSpec(
        name="replace_docx_text",
        category="word",
        operation_type="write",
        description="Find and replace text inside a Word (.docx) document.",
        parameter_hints='{"find_text": "old", "replace_text": "new", "output_filename": "updated.docx"}',
        param_schema=ReplaceDocxTextParams,
        file_rule=FileRule(
            min_files=1,
            max_files=1,
            allowed_extensions=DOCX_EXTENSIONS,
            output_field="output_filename",
            output_extensions=DOCX_EXTENSIONS,
            default_output_filename="updated.docx",
        ),
    ),
    OperationSpec(
        name="create_docx",
        category="word",
        operation_type="write",
        description="Create a new Word (.docx) document from provided text.",
        parameter_hints='{"title": "Title", "content": "Body text", "output_filename": "doc.docx"}',
        param_schema=CreateDocxParams,
        file_rule=FileRule(
            min_files=0,
            max_files=1,
            allowed_extensions=frozenset({".txt"}),
            output_field="output_filename",
            output_extensions=DOCX_EXTENSIONS,
            default_output_filename="document.docx",
        ),
    ),
    # Excel (.xlsx)
    OperationSpec(
        name="read_xlsx",
        category="excel",
        operation_type="read",
        description="Read rows and sheet data from an Excel (.xlsx) workbook.",
        parameter_hints='{"sheet_name": "Sheet1", "max_rows": 50}',
        param_schema=ReadXlsxParams,
        file_rule=FileRule(min_files=1, max_files=1, allowed_extensions=XLSX_EXTENSIONS),
    ),
    OperationSpec(
        name="remove_xlsx_duplicates",
        category="excel",
        operation_type="write",
        description="Remove duplicate rows from an Excel (.xlsx) spreadsheet.",
        parameter_hints='{"sheet_name": "Sheet1", "subset_columns": ["col"], "output_filename": "deduped.xlsx"}',
        param_schema=RemoveXlsxDuplicatesParams,
        file_rule=FileRule(
            min_files=1,
            max_files=1,
            allowed_extensions=XLSX_EXTENSIONS,
            output_field="output_filename",
            output_extensions=XLSX_EXTENSIONS,
            default_output_filename="deduped.xlsx",
        ),
    ),
    OperationSpec(
        name="sort_xlsx_rows",
        category="excel",
        operation_type="write",
        description="Sort spreadsheet rows by a column.",
        parameter_hints='{"column": "Amount", "ascending": true, "output_filename": "sorted.xlsx"}',
        param_schema=SortXlsxRowsParams,
        file_rule=FileRule(
            min_files=1,
            max_files=1,
            allowed_extensions=XLSX_EXTENSIONS,
            output_field="output_filename",
            output_extensions=XLSX_EXTENSIONS,
            default_output_filename="sorted.xlsx",
        ),
    ),
    OperationSpec(
        name="filter_xlsx_rows",
        category="excel",
        operation_type="read",
        description="Filter spreadsheet rows matching a condition.",
        parameter_hints='{"column": "Status", "operator": "eq", "value": "Paid"}',
        param_schema=FilterXlsxRowsParams,
        file_rule=FileRule(min_files=1, max_files=1, allowed_extensions=XLSX_EXTENSIONS),
    ),
    OperationSpec(
        name="modify_xlsx_columns",
        category="excel",
        operation_type="write",
        description="Add or remove a column in an Excel (.xlsx) spreadsheet.",
        parameter_hints='{"action": "add|remove", "column_name": "Notes", "default_value": ""}',
        param_schema=ModifyXlsxColumnsParams,
        file_rule=FileRule(
            min_files=1,
            max_files=1,
            allowed_extensions=XLSX_EXTENSIONS,
            output_field="output_filename",
            output_extensions=XLSX_EXTENSIONS,
            default_output_filename="modified.xlsx",
        ),
    ),
    OperationSpec(
        name="aggregate_xlsx",
        category="excel",
        operation_type="read",
        description="Calculate sum, average, minimum, and maximum for a column.",
        parameter_hints='{"column": "Sales", "metrics": ["sum", "avg", "min", "max"]}',
        param_schema=AggregateXlsxParams,
        file_rule=FileRule(min_files=1, max_files=1, allowed_extensions=XLSX_EXTENSIONS),
    ),
    OperationSpec(
        name="format_xlsx_cells",
        category="excel",
        operation_type="write",
        description="Format headers and cell styling in an Excel (.xlsx) workbook.",
        parameter_hints='{"bold_header": true, "auto_width": true}',
        param_schema=FormatXlsxCellsParams,
        file_rule=FileRule(
            min_files=1,
            max_files=1,
            allowed_extensions=XLSX_EXTENSIONS,
            output_field="output_filename",
            output_extensions=XLSX_EXTENSIONS,
            default_output_filename="formatted.xlsx",
        ),
    ),
    OperationSpec(
        name="summarize_xlsx",
        category="excel",
        operation_type="read",
        description="Generate a summary of sheets, row counts, and columns in an Excel file.",
        param_schema=SummarizeXlsxParams,
        file_rule=FileRule(min_files=1, max_files=1, allowed_extensions=XLSX_EXTENSIONS),
    ),
    # PDF (.pdf)
    OperationSpec(
        name="merge_pdfs",
        category="pdf",
        operation_type="write",
        description="Merge multiple PDF files into a single PDF.",
        parameter_hints='{"output_filename": "final_report.pdf"}',
        param_schema=MergePdfsParams,
        file_rule=FileRule(
            min_files=2,
            allowed_extensions=PDF_EXTENSIONS,
            output_field="output_filename",
            output_extensions=PDF_EXTENSIONS,
            default_output_filename="merged.pdf",
        ),
    ),
    OperationSpec(
        name="extract_pdf_text",
        category="pdf",
        operation_type="read",
        description="Extract text content from a PDF document.",
        parameter_hints='{"pages": [1, 2]}',
        param_schema=ExtractPdfTextParams,
        file_rule=FileRule(min_files=1, max_files=1, allowed_extensions=PDF_EXTENSIONS),
    ),
    OperationSpec(
        name="count_pdf_pages",
        category="pdf",
        operation_type="read",
        description="Count the number of pages in PDF file(s).",
        param_schema=EmptyParams,
        file_rule=FileRule(min_files=1, allowed_extensions=PDF_EXTENSIONS),
    ),
    OperationSpec(
        name="split_pdf",
        category="pdf",
        operation_type="write",
        description="Split a PDF into individual single-page PDF files.",
        parameter_hints='{"output_dir": "split_pages", "prefix": "page"}',
        param_schema=SplitPdfParams,
        file_rule=FileRule(
            min_files=1,
            max_files=1,
            allowed_extensions=PDF_EXTENSIONS,
            output_dir_field="output_dir",
        ),
    ),
    OperationSpec(
        name="extract_pdf_pages",
        category="pdf",
        operation_type="write",
        description="Extract selected page numbers or ranges into a new PDF.",
        parameter_hints='{"pages": [1, 3, 5], "output_filename": "selected.pdf"}',
        param_schema=ExtractPdfPagesParams,
        file_rule=FileRule(
            min_files=1,
            max_files=1,
            allowed_extensions=PDF_EXTENSIONS,
            output_field="output_filename",
            output_extensions=PDF_EXTENSIONS,
            default_output_filename="extracted_pages.pdf",
        ),
    ),
    OperationSpec(
        name="search_pdf_text",
        category="pdf",
        operation_type="read",
        description="Search for specific text across PDF document(s).",
        parameter_hints='{"query": "invoice", "case_sensitive": false}',
        param_schema=SearchTextParams,
        file_rule=FileRule(min_files=1, allowed_extensions=PDF_EXTENSIONS),
    ),
    OperationSpec(
        name="images_to_pdf",
        category="pdf",
        operation_type="write",
        description="Convert and merge image file(s) into a PDF document.",
        parameter_hints='{"output_filename": "images_combined.pdf"}',
        param_schema=ImagesToPdfParams,
        file_rule=FileRule(
            min_files=1,
            allowed_extensions=IMAGE_EXTENSIONS,
            output_field="output_filename",
            output_extensions=PDF_EXTENSIONS,
            default_output_filename="images_combined.pdf",
        ),
    ),
    # Images
    OperationSpec(
        name="convert_image_format",
        category="image",
        operation_type="write",
        description="Convert image(s) to another format (e.g., png, jpg, webp).",
        parameter_hints='{"target_format": "png"}',
        param_schema=ConvertImageFormatParams,
        file_rule=FileRule(
            min_files=1,
            allowed_extensions=IMAGE_EXTENSIONS,
            output_dir_field="output_dir",
        ),
    ),
    OperationSpec(
        name="resize_or_rotate_image",
        category="image",
        operation_type="write",
        description="Resize or rotate image(s).",
        parameter_hints='{"width": 800, "height": 600, "angle": 90}',
        param_schema=ResizeOrRotateImageParams,
        file_rule=FileRule(
            min_files=1,
            allowed_extensions=IMAGE_EXTENSIONS,
            output_field="output_filename",
            output_extensions=IMAGE_EXTENSIONS,
        ),
    ),
    OperationSpec(
        name="get_image_dimensions",
        category="image",
        operation_type="read",
        description="Read image width, height, and format metadata.",
        param_schema=EmptyParams,
        file_rule=FileRule(min_files=1, allowed_extensions=IMAGE_EXTENSIONS),
    ),
    OperationSpec(
        name="create_thumbnails",
        category="image",
        operation_type="write",
        description="Create thumbnail versions of image(s).",
        parameter_hints='{"max_size": 256, "output_dir": "thumbnails"}',
        param_schema=CreateThumbnailsParams,
        file_rule=FileRule(
            min_files=1,
            allowed_extensions=IMAGE_EXTENSIONS,
            output_dir_field="output_dir",
        ),
    ),
    # File management
    OperationSpec(
        name="list_files",
        category="file",
        operation_type="read",
        description="List files inside the project directory or a subfolder.",
        parameter_hints='{"subpath": "", "recursive": false}',
        param_schema=ListFilesParams,
        file_rule=FileRule(min_files=0, max_files=0),
    ),
    OperationSpec(
        name="find_files",
        category="file",
        operation_type="read",
        description="Find files by extension or filename pattern.",
        parameter_hints='{"extension": ".pdf", "pattern": "report"}',
        param_schema=FindFilesParams,
        file_rule=FileRule(min_files=0, max_files=0),
    ),
    OperationSpec(
        name="find_duplicate_files",
        category="file",
        operation_type="read",
        description="Identify duplicate files using content hashes.",
        parameter_hints='{"recursive": true}',
        param_schema=FindDuplicateFilesParams,
        file_rule=FileRule(min_files=0, max_files=0),
    ),
    OperationSpec(
        name="rename_files",
        category="file",
        operation_type="write",
        description="Rename file(s) inside the project directory.",
        parameter_hints='{"prefix": "2026_", "new_names": []}',
        param_schema=RenameFilesParams,
        file_rule=FileRule(min_files=1, allowed_extensions=None),
    ),
    OperationSpec(
        name="organize_files",
        category="file",
        operation_type="write",
        description="Organize files into subfolders by extension or modified date.",
        parameter_hints='{"strategy": "by_extension"}',
        param_schema=OrganizeFilesParams,
        file_rule=FileRule(min_files=0, allowed_extensions=None),
    ),
)

OPERATION_REGISTRY: dict[str, OperationSpec] = {
    spec.name: spec for spec in APPROVED_OPERATIONS
}


class OperationRegistry:
    """Explicit allowlist registry mapping approved operation IDs to Python functions."""

    def __init__(self, specs: dict[str, OperationSpec] | None = None) -> None:
        self._specs: dict[str, OperationSpec] = (
            dict(specs) if specs is not None else dict(OPERATION_REGISTRY)
        )

    @classmethod
    def default(cls) -> OperationRegistry:
        """Create a registry populated with all approved DeskPilot operations."""
        return cls()

    def get(self, operation_id: str) -> OperationSpec | None:
        return self._specs.get(operation_id.strip())

    def contains(self, operation_id: str) -> bool:
        return operation_id.strip() in self._specs

    def list_operations(self) -> tuple[OperationSpec, ...]:
        return tuple(self._specs.values())

    def bind_handler(self, operation_id: str, handler: OperationHandler) -> None:
        """Bind a predefined Python callable to an already-approved operation ID."""
        spec = self.get(operation_id)
        if spec is None:
            raise KeyError(
                f"Cannot bind handler to unapproved operation ID {operation_id!r}."
            )
        if not callable(handler):
            raise TypeError(f"Handler for {operation_id!r} must be callable.")
        self._specs[spec.name] = replace(spec, handler=handler)


def get_operation_spec(intent: str) -> OperationSpec | None:
    """Look up an allowlisted operation specification by canonical intent name."""
    return OPERATION_REGISTRY.get(intent.strip())


def is_allowed_intent(intent: str) -> bool:
    """Return True if the intent name is explicitly allowlisted."""
    return intent.strip() in OPERATION_REGISTRY


def format_operations_for_prompt() -> str:
    """Format the allowlisted operations catalog for injection into the LLM system prompt."""
    lines: list[str] = []
    for spec in APPROVED_OPERATIONS:
        hint = f" params={spec.parameter_hints}" if spec.parameter_hints else ""
        lines.append(
            f"- {spec.name} [{spec.operation_type}] ({spec.category}): {spec.description}{hint}"
        )
    return "\n".join(lines)
