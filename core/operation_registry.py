"""Static allowlist catalog of approved DeskPilot operations.

In Phase 3 this module provides the authoritative operation metadata and
read/write classifications used by the intent parser and validator. Actual
Python tool handlers are registered when file operations are implemented.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


OperationCategory = Literal["word", "excel", "pdf", "image", "file"]
OperationType = Literal["read", "write"]


@dataclass(frozen=True)
class OperationSpec:
    """Declarative specification for an allowlisted DeskPilot operation."""

    name: str
    category: OperationCategory
    operation_type: OperationType
    description: str
    parameter_hints: str = ""


APPROVED_OPERATIONS: tuple[OperationSpec, ...] = (
    # Word (.docx)
    OperationSpec(
        name="merge_docx",
        category="word",
        operation_type="write",
        description="Merge multiple Word (.docx) documents into one document.",
        parameter_hints='{"output_filename": "merged.docx"}',
    ),
    OperationSpec(
        name="extract_docx_text",
        category="word",
        operation_type="read",
        description="Extract readable text from a Word (.docx) document.",
        parameter_hints='{"include_tables": true}',
    ),
    OperationSpec(
        name="count_docx_stats",
        category="word",
        operation_type="read",
        description="Count words and paragraphs in a Word (.docx) document.",
    ),
    OperationSpec(
        name="search_docx_text",
        category="word",
        operation_type="read",
        description="Search for specific text inside Word (.docx) document(s).",
        parameter_hints='{"query": "search term", "case_sensitive": false}',
    ),
    OperationSpec(
        name="replace_docx_text",
        category="word",
        operation_type="write",
        description="Find and replace text inside a Word (.docx) document.",
        parameter_hints='{"find_text": "old", "replace_text": "new", "output_filename": "updated.docx"}',
    ),
    OperationSpec(
        name="create_docx",
        category="word",
        operation_type="write",
        description="Create a new Word (.docx) document from provided text.",
        parameter_hints='{"title": "Title", "content": "Body text", "output_filename": "doc.docx"}',
    ),
    # Excel (.xlsx)
    OperationSpec(
        name="read_xlsx",
        category="excel",
        operation_type="read",
        description="Read rows and sheet data from an Excel (.xlsx) workbook.",
        parameter_hints='{"sheet_name": "Sheet1", "max_rows": 50}',
    ),
    OperationSpec(
        name="remove_xlsx_duplicates",
        category="excel",
        operation_type="write",
        description="Remove duplicate rows from an Excel (.xlsx) spreadsheet.",
        parameter_hints='{"sheet_name": "Sheet1", "subset_columns": ["col"], "output_filename": "deduped.xlsx"}',
    ),
    OperationSpec(
        name="sort_xlsx_rows",
        category="excel",
        operation_type="write",
        description="Sort spreadsheet rows by a column.",
        parameter_hints='{"column": "Amount", "ascending": true, "output_filename": "sorted.xlsx"}',
    ),
    OperationSpec(
        name="filter_xlsx_rows",
        category="excel",
        operation_type="read",
        description="Filter spreadsheet rows matching a condition.",
        parameter_hints='{"column": "Status", "operator": "eq", "value": "Paid"}',
    ),
    OperationSpec(
        name="modify_xlsx_columns",
        category="excel",
        operation_type="write",
        description="Add or remove a column in an Excel (.xlsx) spreadsheet.",
        parameter_hints='{"action": "add|remove", "column_name": "Notes", "default_value": ""}',
    ),
    OperationSpec(
        name="aggregate_xlsx",
        category="excel",
        operation_type="read",
        description="Calculate sum, average, minimum, and maximum for a column.",
        parameter_hints='{"column": "Sales", "metrics": ["sum", "avg", "min", "max"]}',
    ),
    OperationSpec(
        name="format_xlsx_cells",
        category="excel",
        operation_type="write",
        description="Format headers and cell styling in an Excel (.xlsx) workbook.",
        parameter_hints='{"bold_header": true, "auto_width": true}',
    ),
    OperationSpec(
        name="summarize_xlsx",
        category="excel",
        operation_type="read",
        description="Generate a summary of sheets, row counts, and columns in an Excel file.",
    ),
    # PDF (.pdf)
    OperationSpec(
        name="merge_pdfs",
        category="pdf",
        operation_type="write",
        description="Merge multiple PDF files into a single PDF.",
        parameter_hints='{"output_filename": "final_report.pdf"}',
    ),
    OperationSpec(
        name="extract_pdf_text",
        category="pdf",
        operation_type="read",
        description="Extract text content from a PDF document.",
        parameter_hints='{"pages": [1, 2]}',
    ),
    OperationSpec(
        name="count_pdf_pages",
        category="pdf",
        operation_type="read",
        description="Count the number of pages in PDF file(s).",
    ),
    OperationSpec(
        name="split_pdf",
        category="pdf",
        operation_type="write",
        description="Split a PDF into individual single-page PDF files.",
        parameter_hints='{"output_dir": "split_pages", "prefix": "page"}',
    ),
    OperationSpec(
        name="extract_pdf_pages",
        category="pdf",
        operation_type="write",
        description="Extract selected page numbers or ranges into a new PDF.",
        parameter_hints='{"pages": [1, 3, 5], "output_filename": "selected.pdf"}',
    ),
    OperationSpec(
        name="search_pdf_text",
        category="pdf",
        operation_type="read",
        description="Search for specific text across PDF document(s).",
        parameter_hints='{"query": "invoice", "case_sensitive": false}',
    ),
    OperationSpec(
        name="images_to_pdf",
        category="pdf",
        operation_type="write",
        description="Convert and merge image file(s) into a PDF document.",
        parameter_hints='{"output_filename": "images_combined.pdf"}',
    ),
    # Images
    OperationSpec(
        name="convert_image_format",
        category="image",
        operation_type="write",
        description="Convert image(s) to another format (e.g., png, jpg, webp).",
        parameter_hints='{"target_format": "png"}',
    ),
    OperationSpec(
        name="resize_or_rotate_image",
        category="image",
        operation_type="write",
        description="Resize or rotate image(s).",
        parameter_hints='{"width": 800, "height": 600, "angle": 90}',
    ),
    OperationSpec(
        name="get_image_dimensions",
        category="image",
        operation_type="read",
        description="Read image width, height, and format metadata.",
    ),
    OperationSpec(
        name="create_thumbnails",
        category="image",
        operation_type="write",
        description="Create thumbnail versions of image(s).",
        parameter_hints='{"max_size": 256, "output_dir": "thumbnails"}',
    ),
    # File management
    OperationSpec(
        name="list_files",
        category="file",
        operation_type="read",
        description="List files inside the project directory or a subfolder.",
        parameter_hints='{"subpath": "", "recursive": false}',
    ),
    OperationSpec(
        name="find_files",
        category="file",
        operation_type="read",
        description="Find files by extension or filename pattern.",
        parameter_hints='{"extension": ".pdf", "pattern": "report"}',
    ),
    OperationSpec(
        name="find_duplicate_files",
        category="file",
        operation_type="read",
        description="Identify duplicate files using content hashes.",
        parameter_hints='{"recursive": true}',
    ),
    OperationSpec(
        name="rename_files",
        category="file",
        operation_type="write",
        description="Rename file(s) inside the project directory.",
        parameter_hints='{"prefix": "2026_", "new_names": []}',
    ),
    OperationSpec(
        name="organize_files",
        category="file",
        operation_type="write",
        description="Organize files into subfolders by extension or modified date.",
        parameter_hints='{"strategy": "by_extension"}',
    ),
)

OPERATION_REGISTRY: dict[str, OperationSpec] = {
    spec.name: spec for spec in APPROVED_OPERATIONS
}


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
