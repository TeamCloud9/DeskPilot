"""Deterministic file-management tools for DeskPilot."""

from __future__ import annotations

from datetime import datetime, timezone
import fnmatch
import hashlib
from pathlib import Path
import shutil

from config import PROTECTED_DIR_NAMES
from core.output_manager import ExecutionResult
from core.validator import (
    FindDuplicateFilesParams,
    FindFilesParams,
    ListFilesParams,
    OrganizeFilesParams,
    RenameFilesParams,
    ValidatedRequest,
)
from operations import OperationContext
from safety.confirmation import ConfirmationDecision


_PROTECTED_LOWER = frozenset(name.lower() for name in PROTECTED_DIR_NAMES)


def _iter_workspace_files(base_dir: Path, project_root: Path, *, recursive: bool) -> list[Path]:
    """Return sorted non-protected files under base_dir."""
    files: list[Path] = []
    if recursive:
        for item in sorted(base_dir.rglob("*"), key=lambda p: p.as_posix().lower()):
            if any(part.lower() in _PROTECTED_LOWER for part in item.relative_to(project_root).parts):
                continue
            if item.is_file():
                files.append(item)
    else:
        for item in sorted(base_dir.iterdir(), key=lambda p: p.name.lower()):
            if item.name.lower() in _PROTECTED_LOWER:
                continue
            if item.is_file():
                files.append(item)
    return files


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def list_files(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """List files inside the project directory or a validated subfolder."""
    params = req.parameters
    assert isinstance(params, ListFilesParams)
    base_dir = req.subpath or ctx.project_root
    files = _iter_workspace_files(base_dir, ctx.project_root, recursive=params.recursive)
    items = [
        {
            "relative_path": f.relative_to(ctx.project_root).as_posix(),
            "extension": f.suffix.lower(),
            "size_bytes": f.stat().st_size,
        }
        for f in files
    ]
    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Listed {len(items)} file(s) in {base_dir.relative_to(ctx.project_root).as_posix() or '.'}.",
        data={"files": items},
    )


def find_files(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Find files matching an extension or filename pattern."""
    params = req.parameters
    assert isinstance(params, FindFilesParams)
    base_dir = req.subpath or ctx.project_root
    target_ext = (
        params.extension.lower()
        if params.extension and params.extension.startswith(".")
        else (f".{params.extension.lower()}" if params.extension else None)
    )
    pattern = params.pattern.lower() if params.pattern else None

    matches: list[dict[str, object]] = []
    for f in _iter_workspace_files(base_dir, ctx.project_root, recursive=True):
        if target_ext and f.suffix.lower() != target_ext:
            continue
        if pattern:
            name_lower = f.name.lower()
            if "*" in pattern or "?" in pattern:
                if not fnmatch.fnmatch(name_lower, pattern):
                    continue
            elif pattern not in name_lower:
                continue
        matches.append(
            {
                "relative_path": f.relative_to(ctx.project_root).as_posix(),
                "size_bytes": f.stat().st_size,
            }
        )

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Found {len(matches)} matching file(s).",
        data={"matches": matches},
    )


def find_duplicate_files(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Identify duplicate files using SHA-256 content hashes."""
    params = req.parameters
    assert isinstance(params, FindDuplicateFilesParams)
    base_dir = req.subpath or ctx.project_root

    by_hash: dict[str, list[str]] = {}
    for f in _iter_workspace_files(base_dir, ctx.project_root, recursive=params.recursive):
        digest = _sha256_file(f)
        by_hash.setdefault(digest, []).append(f.relative_to(ctx.project_root).as_posix())

    duplicate_groups = [
        {"sha256": digest, "files": paths}
        for digest, paths in by_hash.items()
        if len(paths) > 1
    ]
    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="read",
        summary=f"Found {len(duplicate_groups)} duplicate file group(s).",
        data={"duplicate_groups": duplicate_groups},
    )


def rename_files(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Rename files inside the project directory with collision safety and manifest logging."""
    params = req.parameters
    assert isinstance(params, RenameFilesParams)
    decision = ctx.decision or ConfirmationDecision(request_id="", approved=True)

    outputs: list[Path] = []
    backups: list[Path] = []
    manifest_entries: list[dict[str, str]] = []

    for idx, src in enumerate(req.input_files):
        if params.new_names is not None:
            new_name = params.new_names[idx]
        else:
            stem = src.stem
            if params.find_text:
                stem = stem.replace(params.find_text, params.replace_text)
            new_name = f"{params.prefix}{stem}{params.suffix}{src.suffix}"

        rel_target = (src.parent / new_name).relative_to(ctx.project_root).as_posix()
        proposed = ctx.path_validator.validate_output_path(rel_target)
        final_target, backup = ctx.output_manager.prepare_output_path(proposed, decision)
        if backup:
            backups.append(backup.backup_path)

        src.rename(final_target)
        outputs.append(final_target)
        manifest_entries.append(
            {
                "source": src.relative_to(ctx.project_root).as_posix(),
                "destination": final_target.relative_to(ctx.project_root).as_posix(),
            }
        )

    ctx.backup_manager.write_manifest("rename_files", manifest_entries)
    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Renamed {len(outputs)} file(s).",
        data={"renamed": manifest_entries},
        output_paths=tuple(outputs),
        backup_paths=tuple(backups),
    )


def organize_files(ctx: OperationContext, req: ValidatedRequest) -> ExecutionResult:
    """Organize files into subfolders by extension or modified date."""
    params = req.parameters
    assert isinstance(params, OrganizeFilesParams)
    base_dir = req.subpath or ctx.project_root
    targets = (
        list(req.input_files)
        if req.input_files
        else _iter_workspace_files(base_dir, ctx.project_root, recursive=False)
    )

    outputs: list[Path] = []
    manifest_entries: list[dict[str, str]] = []

    for src in targets:
        if params.strategy == "by_extension":
            folder_name = src.suffix.lstrip(".").lower() or "no_extension"
        else:
            dt = datetime.fromtimestamp(src.stat().st_mtime, tz=timezone.utc)
            folder_name = dt.strftime("%Y-%m")

        dest_dir = ctx.path_validator.validate_directory(
            (base_dir / folder_name).relative_to(ctx.project_root).as_posix(),
            must_exist=False,
        )
        dest_dir.mkdir(parents=True, exist_ok=True)
        proposed = dest_dir / src.name
        final_target = ctx.output_manager.resolve_collision_safe_path(proposed)
        shutil.move(str(src), str(final_target))
        outputs.append(final_target)
        manifest_entries.append(
            {
                "source": src.relative_to(ctx.project_root).as_posix(),
                "destination": final_target.relative_to(ctx.project_root).as_posix(),
            }
        )

    if manifest_entries:
        ctx.backup_manager.write_manifest("organize_files", manifest_entries)

    return ExecutionResult(
        success=True,
        intent=req.intent,
        operation_type="write",
        summary=f"Organized {len(outputs)} file(s) ({params.strategy}).",
        data={"moved": manifest_entries},
        output_paths=tuple(outputs),
    )
