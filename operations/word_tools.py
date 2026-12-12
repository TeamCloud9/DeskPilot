"""Deterministic Word (.docx) tools for DeskPilot using python-docx."""

from __future__ import annotations

from copy import deepcopy

from core.output_manager import ExecutionResult
from core.validator import (
    CreateDocxParams,
    ExtractDocxTextParams,
    MergeDocxParams,
    ReplaceDocxTextParams,
    SearchTextParams,
    ValidatedRequest,
)
from operations import OperationContext
from safety.confirmation import ConfirmationDecision


def _import_docx():
    try:
        import docx
    except ImportError as exc:
        raise RuntimeError("Missing 'python-docx'. Run: pip install -r requirements.txt") from exc
    return docx


def merge_docx(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Merge multiple Word (.docx) documents into one document."""
    docx = _import_docx()
    params = req.parameters
    assert isinstance(params, MergeDocxParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    proposed = req.proposed_outputs[0] if req.proposed_outputs else ctx.path_validator.validate_output_path(params.output_filename)
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".docx"})
    )

    merged = docx.Document(str(req.input_files[0]))
    for src in req.input_files[1:]:
        sub_doc = docx.Document(str(src))
        merged.add_page_break()
        for element in sub_doc.element.body:
            if element.tag.endswith("sectPr"):
                continue
            merged.element.body.append(deepcopy(element))
    merged.save(str(target))

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Merged {len(req.input_files)} Word document(s) into {target.name}.",
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )


def extract_docx_text(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Extract readable text (and optional tables) from a Word (.docx) document."""
    docx = _import_docx()
    params = req.parameters
    assert isinstance(params, ExtractDocxTextParams)
    src = req.input_files[0]
    doc = docx.Document(str(src))

    lines = [p.text for p in doc.paragraphs if p.text.strip()]
    if params.include_tables:
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells)
                if row_text.strip():
                    lines.append(row_text)

    combined = "\n".join(lines)
    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Extracted {len(lines)} text block(s) from {src.name}.",
        data={"text": combined},
    )


def count_docx_stats(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Count words, paragraphs, and tables in a Word (.docx) document."""
    docx = _import_docx()
    src = req.input_files[0]
    doc = docx.Document(str(src))

    non_empty_paras = [p.text for p in doc.paragraphs if p.text.strip()]
    word_count = sum(len(p.split()) for p in non_empty_paras)
    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"{src.name}: {word_count} word(s), {len(non_empty_paras)} non-empty paragraph(s).",
        data={
            "words": word_count,
            "paragraphs": len(non_empty_paras),
            "total_paragraphs": len(doc.paragraphs),
            "tables": len(doc.tables),
        },
    )


def search_docx_text(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Search for specific text inside one or more Word (.docx) documents."""
    docx = _import_docx()
    params = req.parameters
    assert isinstance(params, SearchTextParams)
    needle = params.query if params.case_sensitive else params.query.lower()

    hits: list[dict[str, object]] = []
    for src in req.input_files:
        doc = docx.Document(str(src))
        for idx, para in enumerate(doc.paragraphs, start=1):
            haystack = para.text if params.case_sensitive else para.text.lower()
            if needle in haystack:
                hits.append(
                    {
                        "file": src.relative_to(ctx.project_root).as_posix(),
                        "paragraph": idx,
                        "snippet": para.text[:160],
                    }
                )

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Found '{params.query}' in {len(hits)} paragraph(s).",
        data={"matches": hits},
    )


def replace_docx_text(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Find and replace text inside a Word (.docx) document."""
    docx = _import_docx()
    params = req.parameters
    assert isinstance(params, ReplaceDocxTextParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    src = req.input_files[0]
    proposed = req.proposed_outputs[0]
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".docx"})
    )

    doc = docx.Document(str(src))
    replacements = 0
    for para in doc.paragraphs:
        if params.find_text in para.text:
            replacements += para.text.count(params.find_text)
            para.text = para.text.replace(params.find_text, params.replace_text)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if params.find_text in cell.text:
                    replacements += cell.text.count(params.find_text)
                    cell.text = cell.text.replace(params.find_text, params.replace_text)
    doc.save(str(target))

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Replaced {replacements} occurrence(s) in {target.name}.",
        data={"replacements": replacements},
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )


def create_docx(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Create a new Word (.docx) document from provided text or an input .txt file."""
    docx = _import_docx()
    params = req.parameters
    assert isinstance(params, CreateDocxParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    proposed = req.proposed_outputs[0] if req.proposed_outputs else ctx.path_validator.validate_output_path(params.output_filename)
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".docx"})
    )

    body_text = params.content
    if not body_text and req.input_files:
        body_text = req.input_files[0].read_text(encoding="utf-8")

    doc = docx.Document()
    if params.title:
        doc.add_heading(params.title, level=1)
    for line in body_text.splitlines():
        doc.add_paragraph(line)
    doc.save(str(target))

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Created Word document {target.name}.",
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )
