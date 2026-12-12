"""Deterministic Excel (.xlsx) tools for DeskPilot using openpyxl."""

from __future__ import annotations

from typing import Any

from core.output_manager import ExecutionResult
from core.validator import (
    AggregateXlsxParams,
    FilterXlsxRowsParams,
    FormatXlsxCellsParams,
    ModifyXlsxColumnsParams,
    ReadXlsxParams,
    RemoveXlsxDuplicatesParams,
    SortXlsxRowsParams,
    SummarizeXlsxParams,
    ValidatedRequest,
)
from operations import OperationContext
from safety.confirmation import ConfirmationDecision


def _import_openpyxl():
    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("Missing 'openpyxl'. Run: pip install -r requirements.txt") from exc
    return openpyxl


def _get_sheet(wb: Any, sheet_name: str | None) -> Any:
    if sheet_name is None:
        return wb.active
    if sheet_name not in wb.sheetnames:
        raise ValueError(f"Sheet {sheet_name!r} not found. Available: {wb.sheetnames}")
    return wb[sheet_name]


def _read_headers_and_rows(ws: Any) -> tuple[list[str], list[list[Any]]]:
    all_rows = [list(row) for row in ws.iter_rows(values_only=True)]
    if not all_rows:
        return [], []
    headers = [str(h) if h is not None else f"Column_{idx + 1}" for idx, h in enumerate(all_rows[0])]
    return headers, all_rows[1:]


def _resolve_col_index(headers: list[str], column_name: str) -> int:
    if column_name in headers:
        return headers.index(column_name)
    lowered = [h.strip().lower() for h in headers]
    target = column_name.strip().lower()
    if target in lowered:
        return lowered.index(target)
    raise ValueError(f"Column {column_name!r} not found in headers: {headers}")


def read_xlsx(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Read rows and sheet data from an Excel (.xlsx) workbook."""
    openpyxl = _import_openpyxl()
    params = req.parameters
    assert isinstance(params, ReadXlsxParams)
    src = req.input_files[0]

    wb = openpyxl.load_workbook(str(src), read_only=True, data_only=True)
    try:
        ws = _get_sheet(wb, params.sheet_name)
        headers, rows = _read_headers_and_rows(ws)
        limited = rows[: params.max_rows]
    finally:
        wb.close()

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Read {len(limited)} row(s) from {src.name} ({ws.title}).",
        data={"sheet": ws.title, "headers": headers, "rows": limited, "total_rows": len(rows)},
    )


def remove_xlsx_duplicates(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Remove duplicate rows from an Excel (.xlsx) spreadsheet."""
    openpyxl = _import_openpyxl()
    params = req.parameters
    assert isinstance(params, RemoveXlsxDuplicatesParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    src = req.input_files[0]
    proposed = req.proposed_outputs[0]
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".xlsx"})
    )

    wb = openpyxl.load_workbook(str(src))
    ws = _get_sheet(wb, params.sheet_name)
    headers, rows = _read_headers_and_rows(ws)
    subset_indices = (
        [_resolve_col_index(headers, col) for col in params.subset_columns]
        if params.subset_columns
        else list(range(len(headers)))
    )

    seen: set[tuple[Any, ...]] = set()
    kept_rows: list[list[Any]] = []
    removed = 0
    for row in rows:
        key = tuple(row[i] if i < len(row) else None for i in subset_indices)
        if key in seen:
            removed += 1
        else:
            seen.add(key)
            kept_rows.append(row)

    ws.delete_rows(1, ws.max_row)
    if headers:
        ws.append(headers)
    for row in kept_rows:
        ws.append(row)
    wb.save(str(target))

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Removed {removed} duplicate row(s); saved {target.name}.",
        data={"removed_rows": removed, "remaining_rows": len(kept_rows)},
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )


def sort_xlsx_rows(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Sort spreadsheet rows by a specified column."""
    openpyxl = _import_openpyxl()
    params = req.parameters
    assert isinstance(params, SortXlsxRowsParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    src = req.input_files[0]
    proposed = req.proposed_outputs[0]
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".xlsx"})
    )

    wb = openpyxl.load_workbook(str(src))
    ws = _get_sheet(wb, params.sheet_name)
    headers, rows = _read_headers_and_rows(ws)
    col_idx = _resolve_col_index(headers, params.column)

    def sort_key(r: list[Any]) -> tuple[bool, Any]:
        val = r[col_idx] if col_idx < len(r) else None
        return (val is None, str(val) if isinstance(val, (list, dict)) else (val if val is not None else ""))

    sorted_rows = sorted(rows, key=sort_key, reverse=not params.ascending)
    ws.delete_rows(1, ws.max_row)
    if headers:
        ws.append(headers)
    for row in sorted_rows:
        ws.append(row)
    wb.save(str(target))

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Sorted {len(sorted_rows)} row(s) by '{params.column}' into {target.name}.",
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )


def filter_xlsx_rows(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Filter spreadsheet rows matching a condition."""
    openpyxl = _import_openpyxl()
    params = req.parameters
    assert isinstance(params, FilterXlsxRowsParams)
    src = req.input_files[0]

    wb = openpyxl.load_workbook(str(src), read_only=True, data_only=True)
    try:
        ws = _get_sheet(wb, params.sheet_name)
        headers, rows = _read_headers_and_rows(ws)
        col_idx = _resolve_col_index(headers, params.column)
    finally:
        wb.close()

    def matches(cell_val: Any) -> bool:
        op = params.operator
        target_val = params.value
        if op == "eq":
            return cell_val == target_val
        if op == "ne":
            return cell_val != target_val
        if op == "contains":
            return str(target_val).lower() in str(cell_val or "").lower()
        if cell_val is None:
            return False
        if op == "gt":
            return cell_val > target_val
        if op == "gte":
            return cell_val >= target_val
        if op == "lt":
            return cell_val < target_val
        if op == "lte":
            return cell_val <= target_val
        return False

    filtered = [r for r in rows if matches(r[col_idx] if col_idx < len(r) else None)]
    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Matched {len(filtered)} row(s) where {params.column} {params.operator} {params.value!r}.",
        data={"headers": headers, "rows": filtered},
    )


def modify_xlsx_columns(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Add or remove a column in an Excel (.xlsx) spreadsheet."""
    openpyxl = _import_openpyxl()
    params = req.parameters
    assert isinstance(params, ModifyXlsxColumnsParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    src = req.input_files[0]
    proposed = req.proposed_outputs[0]
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".xlsx"})
    )

    wb = openpyxl.load_workbook(str(src))
    ws = _get_sheet(wb, params.sheet_name)
    headers, rows = _read_headers_and_rows(ws)

    if params.action == "add":
        headers.append(params.column_name)
        for row in rows:
            row.append(params.default_value)
    else:
        col_idx = _resolve_col_index(headers, params.column_name)
        headers.pop(col_idx)
        for row in rows:
            if col_idx < len(row):
                row.pop(col_idx)

    ws.delete_rows(1, ws.max_row)
    if headers:
        ws.append(headers)
    for row in rows:
        ws.append(row)
    wb.save(str(target))

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Column '{params.column_name}' ({params.action}) applied; saved {target.name}.",
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )


def aggregate_xlsx(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Calculate sum, avg, min, and max for a numeric column."""
    openpyxl = _import_openpyxl()
    params = req.parameters
    assert isinstance(params, AggregateXlsxParams)
    src = req.input_files[0]

    wb = openpyxl.load_workbook(str(src), read_only=True, data_only=True)
    try:
        ws = _get_sheet(wb, params.sheet_name)
        headers, rows = _read_headers_and_rows(ws)
        col_idx = _resolve_col_index(headers, params.column)
    finally:
        wb.close()

    nums: list[float] = []
    for row in rows:
        val = row[col_idx] if col_idx < len(row) else None
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            nums.append(float(val))

    if not nums:
        raise ValueError(f"No numeric values found in column '{params.column}'.")

    stats: dict[str, float] = {}
    if "sum" in params.metrics:
        stats["sum"] = sum(nums)
    if "avg" in params.metrics:
        stats["avg"] = sum(nums) / len(nums)
    if "min" in params.metrics:
        stats["min"] = min(nums)
    if "max" in params.metrics:
        stats["max"] = max(nums)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Computed {list(stats.keys())} over {len(nums)} value(s) in '{params.column}'.",
        data={"column": params.column, "count": len(nums), "metrics": stats},
    )


def format_xlsx_cells(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Format headers and auto-size columns in an Excel (.xlsx) workbook."""
    openpyxl = _import_openpyxl()
    from openpyxl.styles import Font, PatternFill

    params = req.parameters
    assert isinstance(params, FormatXlsxCellsParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    src = req.input_files[0]
    proposed = req.proposed_outputs[0]
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".xlsx"})
    )

    wb = openpyxl.load_workbook(str(src))
    ws = _get_sheet(wb, params.sheet_name)

    if params.bold_header and ws.max_row >= 1:
        for cell in ws[1]:
            cell.font = Font(bold=True)
            if params.fill_color:
                clean_hex = params.fill_color.lstrip("#")
                cell.fill = PatternFill(start_color=clean_hex, end_color=clean_hex, fill_type="solid")

    if params.auto_width:
        for col_cells in ws.columns:
            col_letter = col_cells[0].column_letter
            max_len = max((len(str(c.value or "")) for c in col_cells), default=8)
            ws.column_dimensions[col_letter].width = min(max_len + 4, 60)

    wb.save(str(target))
    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Formatted cells in {target.name}.",
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )


def summarize_xlsx(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Generate a summary of sheets, row counts, and columns in an Excel file."""
    openpyxl = _import_openpyxl()
    params = req.parameters
    assert isinstance(params, SummarizeXlsxParams)
    src = req.input_files[0]

    wb = openpyxl.load_workbook(str(src), read_only=True, data_only=True)
    try:
        sheet_names = [params.sheet_name] if params.sheet_name else list(wb.sheetnames)
        sheets_info: list[dict[str, object]] = []
        for name in sheet_names:
            ws = _get_sheet(wb, name)
            headers, rows = _read_headers_and_rows(ws)
            sheets_info.append(
                {
                    "sheet": ws.title,
                    "row_count": len(rows),
                    "column_count": len(headers),
                    "columns": headers,
                }
            )
    finally:
        wb.close()

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Summarized {len(sheets_info)} sheet(s) in {src.name}.",
        data={"file": src.name, "sheets": sheets_info},
    )
