# DeskPilot — Phase 3 Documentation

> **Phase:** 3 — Local Ollama Integration, Intent Parser, Allowlist & Mocked Unit Tests  
> **Commit:** `f78ea98` on `origin/main`

---

## 1. Phase 3 Goal

Connect DeskPilot to a local Ollama HTTP API so plain-language user instructions and bounded file metadata are converted into strictly validated JSON intents—while preventing the model from generating executable Python, shell commands, or arbitrary function calls.

---

## 2. Files Created & Updated

| File | Role |
| :--- | :--- |
| `config.py` | Added `ollama_temperature` (`DESKPILOT_OLLAMA_TEMPERATURE`, default `0.0`), `ollama_format_mode` (`DESKPILOT_OLLAMA_FORMAT_MODE`, default `"auto"`), and `max_prompt_metadata_files` (`50`). |
| `core/operation_registry.py` | Static allowlist catalog (`APPROVED_OPERATIONS`, 30 operations across Word, Excel, PDF, Images, File Management) with immutable `read`/`write` types and prompt formatting. |
| `core/llm_client.py` | Reusable localhost-only `OllamaClient` with `chat_structured()`, configurable temperature, timeout/connection/unavailable-model/malformed-HTTP handling, and structured-output capability fallback. |
| `core/intent_parser.py` | `IntentParser`, `FileMetadata`, `IntentEnvelope`, `INTENT_JSON_SCHEMA`, parser-only system prompt, defensive JSON extraction, and strict allowlist + anti-execution validation. |
| `tests/test_llm_integration.py` | 32 mocked unit tests covering the 4 required parsing scenarios, prompt rules, metadata bounding, format fallback, error handling, temperature, and security checks. |

---

## 3. What Was Built (Concise Breakdown)

### 3.1 Configuration (`config.py`)
- **`ollama_temperature`:** Defaults to `0.0` (deterministic intent parsing), validated in `[0.0, 2.0]`, overridable via `DESKPILOT_OLLAMA_TEMPERATURE`.
- **`ollama_format_mode`:** Defaults to `"auto"` (supports `"auto"`, `"schema"`, `"json"`, `"none"`), overridable via `DESKPILOT_OLLAMA_FORMAT_MODE`.
- **`max_prompt_metadata_files`:** Caps prompt metadata to `50` entries by default.

### 3.2 Allowlist Catalog (`core/operation_registry.py`)
- Defines `OperationSpec` entries for 30 approved DeskPilot operations (`merge_docx`, `extract_pdf_text`, `merge_pdfs`, `remove_xlsx_duplicates`, `list_files`, etc.) with authoritative `read` vs. `write` classifications.
- `format_operations_for_prompt()` injects this single source of truth into the LLM system prompt. Actual Python execution handlers remain deferred to later phases.

### 3.3 Local Ollama HTTP Client (`core/llm_client.py`)
- **Local-only API:** Uses `httpx` against `http://localhost:11434/api/chat` (validated loopback host only, no credentials or cloud APIs).
- **Adaptive Structured Output (`chat_structured`):** In `"auto"` mode, sends `format: INTENT_JSON_SCHEMA`; if a model/runtime rejects schema format (`HTTP 400`/`422`), it falls back to `format: "json"`, then plain mode, and caches the supported mode per model.
- **Error Hierarchy:**
  - `OllamaTimeoutError` (`OllamaConnectionError` subclass) on request timeouts.
  - `OllamaConnectionError` when the local Ollama server is unreachable.
  - `OllamaModelNotFoundError` on `HTTP 404` or `"model ... not found"` errors (fails immediately without format fallback).
  - `MalformedOllamaResponseError` on invalid HTTP JSON or missing `message.content`.

### 3.4 Intent Parser & Security Guards (`core/intent_parser.py`)
- **Parser-Only System Prompt (`build_system_prompt`):** Instructs the model that it is an *intent parser, not an executor*, forbids Python/shell/`eval`/`exec`/arbitrary calls, and specifies the 7-field JSON contract (`intent`, `operation_type`, `files`, `parameters`, `requires_confirmation`, `clarification_needed`, `clarification_question`).
- **Bounded Metadata (`limit_file_metadata`):** Accepts only `FileMetadata` (`relative_path`, `extension`, `size_bytes`, `modified_at`), caps the list size, and excludes file contents.
- **Defensive JSON Extraction (`extract_json_object`):** Strips optional markdown code fences and extracts balanced `{...}` JSON objects via `json.loads` only (never `eval`).
- **Validation & Safety (`validate_intent_payload`):**
  - Enforces `IntentEnvelope` (`extra="forbid"` rejects extra keys such as `python_code`).
  - Rejects unknown/arbitrary `intent` values (`DisallowedOperationError`).
  - Blocks `..` traversal, absolute paths (`/` or `C:\`), null bytes, and shell metacharacters (`;`, `|`, `&`, `` ` ``, `$`) in `files`.
  - Rejects code-execution parameter keys (`code`, `command`, `script`, `eval`, `exec`, `powershell`, etc.) and executable patterns (`eval(`, `exec(`, `os.system(`, `subprocess.`, `$(...)`) inside `parameters`.
  - Enforces registry-authoritative `operation_type` and `requires_confirmation=True` for `write` operations even if the model outputs `"read"` or `false`.
  - Requires a non-empty `clarification_question` when `clarification_needed` is `true`.

---

## 4. Testing & Verification

Ran `.venv/bin/pytest -v` after rebasing onto `origin/main`: **48 passed in 0.14s** (`32` in `tests/test_llm_integration.py` + `16` in `tests/test_setup.py`).

Mocked model response tests demonstrated:
1. **Merging PDFs** (`merge_pdfs`, `write`, `requires_confirmation=True`, `output_filename`).
2. **Extracting PDF text** (`extract_pdf_text`, `read`, `requires_confirmation=False`).
3. **Removing Excel duplicates** (`remove_xlsx_duplicates`, `write`, `requires_confirmation=True`).
4. **Ambiguous request** (`clarification_needed=True` with `clarification_question`).
5. **Failure & security cases:** Malformed/truncated JSON, HTTP JSON errors, timeouts, connection errors, unavailable models, temperature overrides, structured-output fallback caching, bounded metadata, disallowed intents, code-injection payloads, and unsafe file paths.

*(Note: Phase 3 tests use mocked HTTP responses; live inference against a running local Ollama server was not executed in this environment.)*

---

## 5. Summary

Phase 3 delivers DeskPilot's local Ollama intent-parsing layer:
- **Local & Configurable:** `OllamaClient` talks exclusively to `localhost` Ollama over HTTP with configurable `temperature` and adaptive structured-output/JSON-mode fallback.
- **Strict Contract & Safety:** `IntentParser` + `OPERATION_REGISTRY` keep the model strictly as a JSON intent parser—never an executor—blocking arbitrary functions, code/shell payloads, and unsafe paths while enforcing `write` confirmation from the allowlist.
- **Verified:** All **48/48** automated unit tests pass (`0.14s`) using mocked Ollama responses, including PDF merge, PDF text extraction, Excel deduplication, and ambiguous-request clarification.
