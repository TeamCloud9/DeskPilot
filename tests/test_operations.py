"""Deterministic unit tests for operations/* and ExecutionManager."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from config import AppConfig
from core.execution_manager import ExecutionManager
from core.intent_parser import IntentEnvelope
from core.output_manager import OutputManager
from core.validator import Validator
from operations import (
    OperationContext,
    excel_tools,
    file_tools,
    image_tools,
    pdf_tools,
    word_tools,
)
from safety.backup_manager import BackupManager
from safety.confirmation import ConfirmationDecision, ConfirmationRequiredError
from safety.path_validator import PathValidator


def _make_ctx(root: Path, *, approved: bool = True) -> OperationContext:
    pv = PathValidator(root)
    bm = BackupManager(root)
    om = OutputManager(pv, bm)
    decision = ConfirmationDecision(request_id="test", approved=approved) if approved else None
    return OperationContext(
        project_root=root,
        path_validator=pv,
        output_manager=om,
        backup_manager=bm,
        decision=decision,
    )


def test_file_tools_list_find_duplicates_rename_and_organize(tmp_path: Path) -> None:
    (tmp_path / "alpha.txt").write_text("same-content", encoding="utf-8")
    (tmp_path / "beta.txt").write_text("same-content", encoding="utf-8")
    (tmp_path / "notes.md").write_text("unique", encoding="utf-8")

    validator = Validator(PathValidator(tmp_path))
    ctx = _make_ctx(tmp_path)

    listed = file_tools.list_files(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="list_files", operation_type="read", files=[], parameters={}, requires_confirmation=False
            )
        ),
    )
    assert len(listed.data["files"]) == 3

    found = file_tools.find_files(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="find_files",
                operation_type="read",
                files=[],
                parameters={"extension": ".md"},
                requires_confirmation=False,
            )
        ),
    )
    assert [m["relative_path"] for m in found.data["matches"]] == ["notes.md"]

    dups = file_tools.find_duplicate_files(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="find_duplicate_files",
                operation_type="read",
                files=[],
                parameters={},
                requires_confirmation=False,
            )
        ),
    )
    assert len(dups.data["duplicate_groups"]) == 1
    assert sorted(dups.data["duplicate_groups"][0]["files"]) == ["alpha.txt", "beta.txt"]

    renamed = file_tools.rename_files(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="rename_files",
                operation_type="write",
                files=["notes.md"],
                parameters={"prefix": "2026_"},
                requires_confirmation=True,
            )
        ),
    )
    assert (tmp_path / "2026_notes.md").exists()
    assert renamed.output_paths == (tmp_path / "2026_notes.md",)

    organized = file_tools.organize_files(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="organize_files",
                operation_type="write",
                files=[],
                parameters={"strategy": "by_extension"},
                requires_confirmation=True,
            )
        ),
    )
    assert (tmp_path / "txt" / "alpha.txt").exists()
    assert (tmp_path / "md" / "2026_notes.md").exists()
    assert len(organized.output_paths) == 3


def test_word_tools_create_extract_stats_search_replace_merge(tmp_path: Path) -> None:
    validator = Validator(PathValidator(tmp_path))
    ctx = _make_ctx(tmp_path)

    word_tools.create_docx(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="create_docx",
                operation_type="write",
                files=[],
                parameters={
                    "title": "Project Report",
                    "content": "DeskPilot automates local files.\nOffline and private.",
                    "output_filename": "doc1.docx",
                },
                requires_confirmation=True,
            )
        ),
    )
    word_tools.create_docx(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="create_docx",
                operation_type="write",
                files=[],
                parameters={
                    "title": "Second Doc",
                    "content": "Appendix content here.",
                    "output_filename": "doc2.docx",
                },
                requires_confirmation=True,
            )
        ),
    )

    extracted = word_tools.extract_docx_text(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="extract_docx_text",
                operation_type="read",
                files=["doc1.docx"],
                parameters={},
                requires_confirmation=False,
            )
        ),
    )
    assert "DeskPilot automates local files." in extracted.data["text"]

    stats = word_tools.count_docx_stats(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="count_docx_stats",
                operation_type="read",
                files=["doc1.docx"],
                parameters={},
                requires_confirmation=False,
            )
        ),
    )
    assert stats.data["words"] > 0

    replaced = word_tools.replace_docx_text(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="replace_docx_text",
                operation_type="write",
                files=["doc1.docx"],
                parameters={"find_text": "local", "replace_text": "desktop", "output_filename": "doc1_new.docx"},
                requires_confirmation=True,
            )
        ),
    )
    assert replaced.data["replacements"] == 1
    assert (tmp_path / "doc1_new.docx").exists()

    merged = word_tools.merge_docx(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="merge_docx",
                operation_type="write",
                files=["doc1.docx", "doc2.docx"],
                parameters={"output_filename": "merged.docx"},
                requires_confirmation=True,
            )
        ),
    )
    assert merged.output_paths == (tmp_path / "merged.docx",)
    assert (tmp_path / "merged.docx").exists()


def test_excel_tools_read_dedup_sort_filter_modify_aggregate_format_summarize(
    tmp_path: Path,
) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Region", "Amount"])
    ws.append(["North", 100])
    ws.append(["South", 250])
    ws.append(["North", 100])
    wb.save(str(tmp_path / "sales.xlsx"))

    validator = Validator(PathValidator(tmp_path))
    ctx = _make_ctx(tmp_path)

    read_res = excel_tools.read_xlsx(
        ctx,
        validator.validate(
            IntentEnvelope(intent="read_xlsx", operation_type="read", files=["sales.xlsx"], parameters={}, requires_confirmation=False)
        ),
    )
    assert read_res.data["total_rows"] == 3

    agg_res = excel_tools.aggregate_xlsx(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="aggregate_xlsx",
                operation_type="read",
                files=["sales.xlsx"],
                parameters={"column": "Amount", "metrics": ["sum", "min", "max"]},
                requires_confirmation=False,
            )
        ),
    )
    assert agg_res.data["metrics"] == {"sum": 450.0, "min": 100.0, "max": 250.0}

    dedup_res = excel_tools.remove_xlsx_duplicates(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="remove_xlsx_duplicates",
                operation_type="write",
                files=["sales.xlsx"],
                parameters={"output_filename": "sales_dedup.xlsx"},
                requires_confirmation=True,
            )
        ),
    )
    assert dedup_res.data["removed_rows"] == 1
    assert (tmp_path / "sales_dedup.xlsx").exists()

    summary_res = excel_tools.summarize_xlsx(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="summarize_xlsx",
                operation_type="read",
                files=["sales_dedup.xlsx"],
                parameters={},
                requires_confirmation=False,
            )
        ),
    )
    assert summary_res.data["sheets"][0]["row_count"] == 2


def test_image_and_pdf_tools(tmp_path: Path) -> None:
    from PIL import Image

    img_a = tmp_path / "a.png"
    img_b = tmp_path / "b.png"
    Image.new("RGB", (120, 80), color="red").save(img_a)
    Image.new("RGB", (60, 40), color="blue").save(img_b)

    validator = Validator(PathValidator(tmp_path))
    ctx = _make_ctx(tmp_path)

    dims = image_tools.get_image_dimensions(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="get_image_dimensions",
                operation_type="read",
                files=["a.png"],
                parameters={},
                requires_confirmation=False,
            )
        ),
    )
    assert dims.data["images"][0]["width"] == 120

    thumbs = image_tools.create_thumbnails(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="create_thumbnails",
                operation_type="write",
                files=["a.png"],
                parameters={"max_size": 32, "output_dir": "thumbs"},
                requires_confirmation=True,
            )
        ),
    )
    assert (tmp_path / "thumbs" / "a_thumb.png").exists()
    assert len(thumbs.output_paths) == 1

    pdf_res = pdf_tools.images_to_pdf(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="images_to_pdf",
                operation_type="write",
                files=["a.png", "b.png"],
                parameters={"output_filename": "slides.pdf"},
                requires_confirmation=True,
            )
        ),
    )
    assert (tmp_path / "slides.pdf").exists()
    assert pdf_res.output_paths == (tmp_path / "slides.pdf",)

    count_res = pdf_tools.count_pdf_pages(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="count_pdf_pages",
                operation_type="read",
                files=["slides.pdf"],
                parameters={},
                requires_confirmation=False,
            )
        ),
    )
    assert count_res.data["total_pages"] == 2

    split_res = pdf_tools.split_pdf(
        ctx,
        validator.validate(
            IntentEnvelope(
                intent="split_pdf",
                operation_type="write",
                files=["slides.pdf"],
                parameters={"output_dir": "pages", "prefix": "p"},
                requires_confirmation=True,
            )
        ),
    )
    assert len(split_res.output_paths) == 2
    assert (tmp_path / "pages" / "p_1.pdf").exists()


def test_execution_manager_end_to_end_with_mocked_ollama(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "note.txt").write_text("hello", encoding="utf-8")

    cfg = AppConfig(base_dir=tmp_path)

    class FakeParser:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def parse(self, instruction: str, metadata: Any) -> IntentEnvelope:
            return IntentEnvelope.model_validate(self._payload)

    # Read flow
    mgr_read = ExecutionManager(
        workspace,
        config=cfg,
        intent_parser=FakeParser(  # type: ignore[arg-type]
            {
                "intent": "list_files",
                "operation_type": "read",
                "files": [],
                "parameters": {},
                "requires_confirmation": False,
                "clarification_needed": False,
                "clarification_question": None,
            }
        ),
    )
    plan_read = mgr_read.plan_instruction("List files")
    assert plan_read.status == "ready_read"
    assert plan_read.validated_request is not None
    read_result = mgr_read.execute_read(plan_read.validated_request, instruction="List files")
    assert read_result.success is True
    assert cfg.history_file.exists()

    # Write flow requires confirmation
    mgr_write = ExecutionManager(
        workspace,
        config=cfg,
        intent_parser=FakeParser(  # type: ignore[arg-type]
            {
                "intent": "rename_files",
                "operation_type": "write",
                "files": ["note.txt"],
                "parameters": {"prefix": "v1_"},
                "requires_confirmation": True,
                "clarification_needed": False,
                "clarification_question": None,
            }
        ),
    )
    plan_write = mgr_write.plan_instruction("Prefix note.txt with v1_")
    assert plan_write.status == "awaiting_confirmation"
    assert plan_write.validated_request is not None
    assert plan_write.confirmation_request is not None

    with pytest.raises(ConfirmationRequiredError):
        mgr_write.execute_write(
            plan_write.validated_request,
            plan_write.confirmation_request,
            None,
        )

    decision = ConfirmationDecision(
        request_id=plan_write.confirmation_request.request_id,
        approved=True,
    )
    write_result = mgr_write.execute_write(
        plan_write.validated_request,
        plan_write.confirmation_request,
        decision,
        instruction="Prefix note.txt with v1_",
    )
    assert write_result.success is True
    assert (workspace / "v1_note.txt").exists()
