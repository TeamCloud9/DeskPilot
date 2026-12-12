"""Deterministic PDF tools for DeskPilot using pypdf and Pillow."""

from __future__ import annotations

from pathlib import Path

from core.output_manager import ExecutionResult
from core.validator import (
    ExtractPdfPagesParams,
    ExtractPdfTextParams,
    ImagesToPdfParams,
    MergePdfsParams,
    SearchTextParams,
    SplitPdfParams,
    ValidatedRequest,
)
from operations import OperationContext
from safety.confirmation import ConfirmationDecision


def _import_pypdf():
    try:
        import pypdf
    except ImportError as exc:
        raise RuntimeError("Missing 'pypdf'. Run: pip install -r requirements.txt") from exc
    return pypdf


def merge_pdfs(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Merge multiple PDF files into a single PDF."""
    pypdf = _import_pypdf()
    params = req.parameters
    assert isinstance(params, MergePdfsParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    proposed = req.proposed_outputs[0] if req.proposed_outputs else ctx.path_validator.validate_output_path(params.output_filename)
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".pdf"})
    )

    writer = pypdf.PdfWriter()
    for src in req.input_files:
        reader = pypdf.PdfReader(str(src))
        for page in reader.pages:
            writer.add_page(page)
    with target.open("wb") as handle:
        writer.write(handle)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Merged {len(req.input_files)} PDFs into {target.name}.",
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )


def extract_pdf_text(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Extract text content from a PDF document."""
    pypdf = _import_pypdf()
    params = req.parameters
    assert isinstance(params, ExtractPdfTextParams)
    src = req.input_files[0]
    reader = pypdf.PdfReader(str(src))
    total_pages = len(reader.pages)

    selected_indices = (
        [p - 1 for p in params.pages if 1 <= p <= total_pages]
        if params.pages
        else list(range(total_pages))
    )
    chunks: list[str] = []
    for idx in selected_indices:
        text = reader.pages[idx].extract_text() or ""
        chunks.append(text)

    combined = "\n".join(chunks).strip()
    if not combined:
        summary = f"0 extractable text characters in {src.name} (PDF may be scanned/image-based)."
    else:
        summary = f"Extracted {len(combined)} character(s) from {len(selected_indices)} page(s) of {src.name}."

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=summary,
        data={"text": combined, "page_count": total_pages},
    )


def count_pdf_pages(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Count pages in one or more PDF files."""
    pypdf = _import_pypdf()
    counts: list[dict[str, object]] = []
    total = 0
    for src in req.input_files:
        reader = pypdf.PdfReader(str(src))
        n = len(reader.pages)
        total += n
        counts.append({"file": src.relative_to(ctx.project_root).as_posix(), "pages": n})

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Counted {total} total page(s) across {len(counts)} PDF(s).",
        data={"files": counts, "total_pages": total},
    )


def split_pdf(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Split a PDF into individual single-page PDF files."""
    pypdf = _import_pypdf()
    params = req.parameters
    assert isinstance(params, SplitPdfParams)
    src = req.input_files[0]
    out_dir = req.output_dir or ctx.path_validator.validate_directory(params.output_dir, must_exist=False)
    out_dir.mkdir(parents=True, exist_ok=True)

    reader = pypdf.PdfReader(str(src))
    outputs: list[Path] = []
    for idx, page in enumerate(reader.pages, start=1):
        writer = pypdf.PdfWriter()
        writer.add_page(page)
        candidate = ctx.output_manager.resolve_collision_safe_path(
            out_dir / f"{params.prefix}_{idx}.pdf"
        )
        with candidate.open("wb") as handle:
            writer.write(handle)
        outputs.append(candidate)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Split {src.name} into {len(outputs)} single-page PDF(s).",
        output_paths=tuple(outputs),
    )


def extract_pdf_pages(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Extract selected 1-based page numbers into a new PDF."""
    pypdf = _import_pypdf()
    params = req.parameters
    assert isinstance(params, ExtractPdfPagesParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    src = req.input_files[0]
    reader = pypdf.PdfReader(str(src))
    total_pages = len(reader.pages)

    invalid = [p for p in params.pages if p < 1 or p > total_pages]
    if invalid:
        raise ValueError(f"Page number(s) out of range (1..{total_pages}): {invalid}")

    proposed = req.proposed_outputs[0] if req.proposed_outputs else ctx.path_validator.validate_output_path(params.output_filename)
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".pdf"})
    )

    writer = pypdf.PdfWriter()
    for page_num in params.pages:
        writer.add_page(reader.pages[page_num - 1])
    with target.open("wb") as handle:
        writer.write(handle)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Extracted {len(params.pages)} page(s) from {src.name} into {target.name}.",
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )


def search_pdf_text(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Search for text across one or more PDF files."""
    pypdf = _import_pypdf()
    params = req.parameters
    assert isinstance(params, SearchTextParams)
    needle = params.query if params.case_sensitive else params.query.lower()

    hits: list[dict[str, object]] = []
    for src in req.input_files:
        reader = pypdf.PdfReader(str(src))
        for page_idx, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            haystack = text if params.case_sensitive else text.lower()
            if needle in haystack:
                hits.append(
                    {
                        "file": src.relative_to(ctx.project_root).as_posix(),
                        "page": page_idx,
                    }
                )

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Found '{params.query}' on {len(hits)} page(s).",
        data={"matches": hits},
    )


def images_to_pdf(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Convert and merge one or more images into a single PDF document."""
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Missing 'Pillow'. Run: pip install -r requirements.txt") from exc

    params = req.parameters
    assert isinstance(params, ImagesToPdfParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    proposed = req.proposed_outputs[0] if req.proposed_outputs else ctx.path_validator.validate_output_path(params.output_filename)
    target, backup = ctx.output_manager.prepare_output_path(
        proposed, decision, allowed_extensions=frozenset({".pdf"})
    )

    pil_images = []
    for src in req.input_files:
        with Image.open(src) as img:
            pil_images.append(img.convert("RGB"))

    first, rest = pil_images[0], pil_images[1:]
    first.save(target, "PDF", save_all=True, append_images=rest)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Converted {len(pil_images)} image(s) into {target.name}.",
        output_paths=(target,),
        backup_paths=(backup.backup_path,) if backup else (),
    )
