"""Unit tests for Phase 3 Ollama integration and strict LLM intent parsing."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from config import AppConfig, load_config
from core.intent_parser import (
    DisallowedOperationError,
    FileMetadata,
    INTENT_JSON_SCHEMA,
    IntentEnvelope,
    IntentParser,
    IntentValidationError,
    MalformedModelResponseError,
    build_system_prompt,
    extract_json_object,
)
from core.llm_client import (
    MalformedOllamaResponseError,
    OllamaClient,
    OllamaConnectionError,
    OllamaModelNotFoundError,
    OllamaTimeoutError,
)


class MockHttpResponse:
    """Minimal fake HTTPX response object for testing OllamaClient."""

    def __init__(
        self,
        *,
        status_code: int = 200,
        json_data: Any = None,
        text: str = "",
        json_error: bool = False,
    ) -> None:
        self.status_code = status_code
        self._json_data = json_data
        self.text = text
        self._json_error = json_error

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise FakeHttpStatusError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        if self._json_error:
            raise ValueError("Invalid JSON body")
        return self._json_data


class FakeConnectError(Exception):
    pass


class FakeTimeoutException(Exception):
    pass


class FakeHttpError(Exception):
    pass


class FakeHttpStatusError(FakeHttpError):
    pass


def _install_fake_httpx(monkeypatch: pytest.MonkeyPatch, post_handler: Any) -> list[dict[str, Any]]:
    """Patch core.llm_client._import_httpx and capture outgoing POST payloads."""
    captured_requests: list[dict[str, Any]] = []

    class FakeHttpClient:
        def __init__(self, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> FakeHttpClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(self, url: str, json: dict[str, Any]) -> MockHttpResponse:
            captured_requests.append({"url": url, "json": json, "timeout": self.timeout})
            return post_handler(url, json)

    fake_httpx = SimpleNamespace(
        Client=FakeHttpClient,
        ConnectError=FakeConnectError,
        TimeoutException=FakeTimeoutException,
        HTTPError=FakeHttpError,
    )
    monkeypatch.setattr("core.llm_client._import_httpx", lambda: fake_httpx)
    return captured_requests


def _sample_metadata() -> list[FileMetadata]:
    return [
        FileMetadata(relative_path="report1.pdf", extension=".pdf", size_bytes=1200),
        FileMetadata(relative_path="report2.pdf", extension=".pdf", size_bytes=1500),
        FileMetadata(relative_path="report3.pdf", extension=".pdf", size_bytes=1800),
        FileMetadata(relative_path="sales.xlsx", extension=".xlsx", size_bytes=4200),
        FileMetadata(relative_path="notes.docx", extension=".docx", size_bytes=980),
    ]


# ---------------------------------------------------------------------------
# Required Demonstrations (Mocked Model Responses)
# ---------------------------------------------------------------------------


def test_parse_merge_pdfs_intent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    model_json = json.dumps(
        {
            "intent": "merge_pdfs",
            "operation_type": "write",
            "files": ["report1.pdf", "report2.pdf", "report3.pdf"],
            "parameters": {"output_filename": "final_report.pdf"},
            "requires_confirmation": True,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )
    captured = _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    result = parser.parse(
        "Merge report1.pdf, report2.pdf, and report3.pdf into final_report.pdf",
        _sample_metadata(),
    )

    assert isinstance(result, IntentEnvelope)
    assert result.intent == "merge_pdfs"
    assert result.operation_type == "write"
    assert result.files == ["report1.pdf", "report2.pdf", "report3.pdf"]
    assert result.parameters == {"output_filename": "final_report.pdf"}
    assert result.requires_confirmation is True
    assert result.clarification_needed is False
    assert result.clarification_question is None

    assert len(captured) == 1
    sent = captured[0]
    assert sent["url"] == "http://localhost:11434/api/chat"
    assert sent["json"]["model"] == "qwen2.5:3b"
    assert sent["json"]["stream"] is False
    assert sent["json"]["options"] == {"temperature": 0.0}
    assert sent["json"]["format"] == INTENT_JSON_SCHEMA
    assert sent["json"]["messages"][0]["role"] == "system"
    assert "intent parser, NOT an executor" in sent["json"]["messages"][0]["content"]
    assert "report1.pdf" in sent["json"]["messages"][1]["content"]


def test_parse_extract_pdf_text_intent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    model_json = json.dumps(
        {
            "intent": "extract_pdf_text",
            "operation_type": "read",
            "files": ["report1.pdf"],
            "parameters": {},
            "requires_confirmation": False,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    result = parser.parse("Extract text from report1.pdf", _sample_metadata())

    assert result.intent == "extract_pdf_text"
    assert result.operation_type == "read"
    assert result.files == ["report1.pdf"]
    assert result.parameters == {}
    assert result.requires_confirmation is False
    assert result.clarification_needed is False


def test_parse_remove_excel_duplicates_intent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    model_json = json.dumps(
        {
            "intent": "remove_xlsx_duplicates",
            "operation_type": "write",
            "files": ["sales.xlsx"],
            "parameters": {"output_filename": "sales_deduped.xlsx"},
            "requires_confirmation": True,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    result = parser.parse(
        "Remove duplicate rows from sales.xlsx and save as sales_deduped.xlsx",
        _sample_metadata(),
    )

    assert result.intent == "remove_xlsx_duplicates"
    assert result.operation_type == "write"
    assert result.files == ["sales.xlsx"]
    assert result.parameters == {"output_filename": "sales_deduped.xlsx"}
    assert result.requires_confirmation is True
    assert result.clarification_needed is False


def test_parse_ambiguous_request_triggers_clarification(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    model_json = json.dumps(
        {
            "intent": None,
            "operation_type": "read",
            "files": [],
            "parameters": {},
            "requires_confirmation": False,
            "clarification_needed": True,
            "clarification_question": "Which files would you like to merge (the PDFs or Word documents), and what output filename should be used?",
        }
    )
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    result = parser.parse("Merge the files", _sample_metadata())

    assert result.clarification_needed is True
    assert result.clarification_question is not None and "Which files" in result.clarification_question
    assert result.requires_confirmation is False
    assert result.intent is None


# ---------------------------------------------------------------------------
# Prompt, Metadata Limiting & Structured Output Fallback
# ---------------------------------------------------------------------------


def test_system_prompt_defines_parser_role_and_forbids_execution() -> None:
    prompt = build_system_prompt()
    assert "intent parser, NOT an executor" in prompt
    assert "NEVER write Python code, shell/PowerShell commands" in prompt
    assert "merge_pdfs" in prompt
    assert "extract_pdf_text" in prompt
    assert "remove_xlsx_duplicates" in prompt


def test_file_metadata_is_bounded_and_excludes_contents(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path, max_prompt_metadata_files=5)
    many_files = [
        {"relative_path": f"doc_{idx}.pdf", "extension": ".pdf", "size_bytes": 100 + idx}
        for idx in range(25)
    ]
    model_json = json.dumps(
        {
            "intent": "list_files",
            "operation_type": "read",
            "files": [],
            "parameters": {},
            "requires_confirmation": False,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )
    captured = _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    parser.parse("List my files", many_files)

    user_msg = captured[0]["json"]["messages"][1]["content"]
    assert "(showing 5 of 25 files)" in user_msg
    assert "doc_4.pdf" in user_msg
    assert "doc_10.pdf" not in user_msg


def test_structured_output_falls_back_from_schema_to_json_to_plain(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path, ollama_format_mode="auto")
    fenced_response = (
        "Here is the parsed operation:\n```json\n"
        + json.dumps(
            {
                "intent": "count_pdf_pages",
                "operation_type": "read",
                "files": ["report1.pdf"],
                "parameters": {},
                "requires_confirmation": False,
                "clarification_needed": False,
                "clarification_question": None,
            }
        )
        + "\n```"
    )
    attempts: list[Any] = []

    def handler(url: str, body: dict[str, Any]) -> MockHttpResponse:
        fmt = body.get("format")
        attempts.append(fmt)
        if isinstance(fmt, dict):
            return MockHttpResponse(
                status_code=400, json_data={"error": "json schema format not supported"}
            )
        if fmt == "json":
            return MockHttpResponse(
                status_code=400, json_data={"error": "json format unsupported for model"}
            )
        return MockHttpResponse(json_data={"message": {"content": fenced_response}})

    _install_fake_httpx(monkeypatch, handler)
    client = OllamaClient(cfg)
    parser = IntentParser(client, cfg)

    first = parser.parse("Count pages in report1.pdf", _sample_metadata())
    assert first.intent == "count_pdf_pages"
    assert attempts == [INTENT_JSON_SCHEMA, "json", None]

    # Capability 'none' is cached, so the second call goes straight to no 'format' key.
    attempts.clear()
    second = parser.parse("Count pages in report1.pdf", _sample_metadata())
    assert second.intent == "count_pdf_pages"
    assert attempts == [None]


# ---------------------------------------------------------------------------
# Error Handling: Malformed Responses, Timeouts, Unavailable Models & Temperature
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_output",
    [
        "",
        "   ",
        "I have merged your PDF files now.",
        '{"intent": "merge_pdfs", "operation_type": ',
        '["merge_pdfs", "extract_pdf_text"]',
    ],
)
def test_extract_json_object_rejects_malformed_outputs(bad_output: str) -> None:
    with pytest.raises(MalformedModelResponseError):
        extract_json_object(bad_output)


def test_http_malformed_json_raises_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(status_code=200, json_error=True),
    )
    client = OllamaClient(cfg)
    with pytest.raises(MalformedOllamaResponseError):
        client.chat([{"role": "user", "content": "hi"}])


def test_missing_message_content_raises_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(status_code=200, json_data={"message": {}}),
    )
    client = OllamaClient(cfg)
    with pytest.raises(MalformedOllamaResponseError):
        client.chat([{"role": "user", "content": "hi"}])


def test_timeout_handling_raises_ollama_timeout_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path, ollama_timeout_seconds=12.0)

    def raise_timeout(url: str, body: dict[str, Any]) -> MockHttpResponse:
        raise FakeTimeoutException("timed out")

    _install_fake_httpx(monkeypatch, raise_timeout)
    client = OllamaClient(cfg)
    with pytest.raises(OllamaTimeoutError, match="12.0s"):
        client.chat([{"role": "user", "content": "hi"}])


def test_connection_error_raises_ollama_connection_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)

    def raise_connect(url: str, body: dict[str, Any]) -> MockHttpResponse:
        raise FakeConnectError("connection refused")

    _install_fake_httpx(monkeypatch, raise_connect)
    client = OllamaClient(cfg)
    with pytest.raises(OllamaConnectionError):
        client.chat([{"role": "user", "content": "hi"}])


@pytest.mark.parametrize(
    "status_code,payload",
    [
        (404, {"error": "model 'missing:3b' not found"}),
        (400, {"error": "model 'missing:3b' not found, try pulling it first"}),
    ],
)
def test_unavailable_model_raises_model_not_found_without_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    status_code: int,
    payload: dict[str, str],
) -> None:
    cfg = AppConfig(base_dir=tmp_path, ollama_model="missing:3b")
    captured = _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(status_code=status_code, json_data=payload),
    )
    client = OllamaClient(cfg)
    with pytest.raises(OllamaModelNotFoundError, match="ollama pull missing:3b"):
        client.chat_structured(
            [{"role": "user", "content": "hi"}],
            response_schema=INTENT_JSON_SCHEMA,
        )
    # Should fail immediately instead of retrying other format modes.
    assert len(captured) == 1


def test_configurable_temperature_from_env_and_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DESKPILOT_OLLAMA_TEMPERATURE", "0.25")
    cfg = load_config()
    assert cfg.ollama_temperature == 0.25

    model_json = json.dumps(
        {
            "intent": "list_files",
            "operation_type": "read",
            "files": [],
            "parameters": {},
            "requires_confirmation": False,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )
    captured = _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    parser.parse("List files", _sample_metadata())
    parser.parse("List files", _sample_metadata(), temperature=0.6)

    assert captured[0]["json"]["options"]["temperature"] == 0.25
    assert captured[1]["json"]["options"]["temperature"] == 0.6


def test_invalid_temperature_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        AppConfig(base_dir=tmp_path, ollama_temperature=2.5)


# ---------------------------------------------------------------------------
# Security: Reject Executable Code, Shell Commands & Arbitrary Calls
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_intent",
    [
        "execute_python",
        "run_shell",
        "os.system",
        "eval",
        "delete_all_files",
    ],
)
def test_disallowed_or_arbitrary_function_intent_is_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bad_intent: str
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    model_json = json.dumps(
        {
            "intent": bad_intent,
            "operation_type": "write",
            "files": ["report1.pdf"],
            "parameters": {},
            "requires_confirmation": True,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    with pytest.raises(DisallowedOperationError):
        parser.parse("Do something unsafe", _sample_metadata())


def test_extra_code_field_in_json_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    model_json = json.dumps(
        {
            "intent": "merge_pdfs",
            "operation_type": "write",
            "files": ["report1.pdf", "report2.pdf"],
            "parameters": {"output_filename": "out.pdf"},
            "requires_confirmation": True,
            "clarification_needed": False,
            "clarification_question": None,
            "python_code": "import os; os.system('whoami')",
        }
    )
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    with pytest.raises(IntentValidationError):
        parser.parse("Merge pdfs", _sample_metadata())


def test_executable_parameter_keys_and_payloads_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    parser = IntentParser(OllamaClient(cfg), cfg)

    payloads = [
        {"command": "powershell -Command Remove-Item *"},
        {"output_filename": "eval(open('secret.txt').read())"},
        {"nested": {"script": "import subprocess; subprocess.run(['ls'])"}},
    ]
    for params in payloads:
        model_json = json.dumps(
            {
                "intent": "merge_pdfs",
                "operation_type": "write",
                "files": ["report1.pdf", "report2.pdf"],
                "parameters": params,
                "requires_confirmation": True,
                "clarification_needed": False,
                "clarification_question": None,
            }
        )
        _install_fake_httpx(
            monkeypatch,
            lambda url, body, mj=model_json: MockHttpResponse(
                json_data={"message": {"content": mj}}
            ),
        )
        with pytest.raises(DisallowedOperationError):
            parser.parse("Merge pdfs", _sample_metadata())


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "../outside.pdf",
        "/etc/passwd",
        "C:\\Windows\\System32\\cmd.exe",
        "report1.pdf; rm -rf /",
    ],
)
def test_unsafe_paths_in_model_output_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, unsafe_path: str
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    model_json = json.dumps(
        {
            "intent": "extract_pdf_text",
            "operation_type": "read",
            "files": [unsafe_path],
            "parameters": {},
            "requires_confirmation": False,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    with pytest.raises(IntentValidationError):
        parser.parse("Extract text", _sample_metadata())


def test_registry_enforces_write_confirmation_even_if_model_claims_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = AppConfig(base_dir=tmp_path)
    model_json = json.dumps(
        {
            "intent": "merge_pdfs",
            "operation_type": "read",
            "files": ["report1.pdf", "report2.pdf"],
            "parameters": {"output_filename": "out.pdf"},
            "requires_confirmation": False,
            "clarification_needed": False,
            "clarification_question": None,
        }
    )
    _install_fake_httpx(
        monkeypatch,
        lambda url, body: MockHttpResponse(json_data={"message": {"content": model_json}}),
    )

    parser = IntentParser(OllamaClient(cfg), cfg)
    result = parser.parse("Merge report1.pdf and report2.pdf", _sample_metadata())

    assert result.operation_type == "write"
    assert result.requires_confirmation is True
