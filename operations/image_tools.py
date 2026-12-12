"""Deterministic image tools for DeskPilot using Pillow."""

from __future__ import annotations

from pathlib import Path

from core.output_manager import ExecutionResult
from core.validator import (
    ConvertImageFormatParams,
    CreateThumbnailsParams,
    ResizeOrRotateImageParams,
    ValidatedRequest,
)
from operations import OperationContext
from safety.confirmation import ConfirmationDecision


def _import_pil_image():
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Missing 'Pillow'. Run: pip install -r requirements.txt") from exc
    return Image


def convert_image_format(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Convert one or more images to another image format."""
    Image = _import_pil_image()
    params = req.parameters
    assert isinstance(params, ConvertImageFormatParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    fmt = params.target_format.lower()
    pil_fmt = "JPEG" if fmt in {"jpg", "jpeg"} else fmt.upper()
    out_dir = req.output_dir
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    outputs: list[Path] = []
    backups: list[Path] = []
    for src in req.input_files:
        dest_dir = out_dir or src.parent
        proposed = dest_dir / f"{src.stem}.{fmt}"
        target, backup = ctx.output_manager.prepare_output_path(proposed, decision)
        if backup:
            backups.append(backup.backup_path)
        with Image.open(src) as img:
            converted = img.convert("RGB") if pil_fmt == "JPEG" else img
            converted.save(target, format=pil_fmt)
        outputs.append(target)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Converted {len(outputs)} image(s) to {fmt.upper()}.",
        output_paths=tuple(outputs),
        backup_paths=tuple(backups),
    )


def resize_or_rotate_image(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Resize and/or rotate one or more images."""
    Image = _import_pil_image()
    params = req.parameters
    assert isinstance(params, ResizeOrRotateImageParams)
    if params.width is None and params.height is None and params.angle is None:
        raise ValueError("Provide at least one of width, height, or angle.")
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    outputs: list[Path] = []
    backups: list[Path] = []
    for idx, src in enumerate(req.input_files):
        if idx == 0 and params.output_filename:
            proposed = ctx.path_validator.validate_output_path(params.output_filename)
        else:
            proposed = src.with_name(f"{src.stem}_edited{src.suffix}")

        target, backup = ctx.output_manager.prepare_output_path(proposed, decision)
        if backup:
            backups.append(backup.backup_path)

        with Image.open(src) as img:
            result_img = img.copy()
            if params.width is not None or params.height is not None:
                orig_w, orig_h = result_img.size
                new_w = params.width or max(1, round(orig_w * (params.height / orig_h)))
                new_h = params.height or max(1, round(orig_h * (params.width / orig_w)))
                result_img = result_img.resize((new_w, new_h))
            if params.angle is not None:
                result_img = result_img.rotate(params.angle, expand=True)
            result_img.save(target)
        outputs.append(target)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Processed {len(outputs)} image(s).",
        output_paths=tuple(outputs),
        backup_paths=tuple(backups),
    )


def get_image_dimensions(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Read width, height, and format metadata for one or more images."""
    Image = _import_pil_image()
    details: list[dict[str, object]] = []
    for src in req.input_files:
        with Image.open(src) as img:
            details.append(
                {
                    "file": src.relative_to(ctx.project_root).as_posix(),
                    "width": img.width,
                    "height": img.height,
                    "format": img.format,
                    "mode": img.mode,
                }
            )
    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Read dimensions for {len(details)} image(s).",
        data={"images": details},
    )


def create_thumbnails(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Create thumbnail versions of one or more images."""
    Image = _import_pil_image()
    params = req.parameters
    assert isinstance(params, CreateThumbnailsParams)
    out_dir = req.output_dir or ctx.path_validator.validate_directory(params.output_dir, must_exist=False)
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs: list[Path] = []
    for src in req.input_files:
        target = ctx.output_manager.resolve_collision_safe_path(
            out_dir / f"{src.stem}_thumb{src.suffix}"
        )
        with Image.open(src) as img:
            thumb = img.copy()
            thumb.thumbnail((params.max_size, params.max_size))
            thumb.save(target)
        outputs.append(target)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Created {len(outputs)} thumbnail(s) (max {params.max_size}px).",
        output_paths=tuple(outputs),
    )
