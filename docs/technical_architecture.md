# DeskPilot — Phase 1 Technical Architecture

> **Status:** Approved (Phase 1)  
> **Core Principle:** The local LLM understands *what* the user wants (structured JSON intent + parameters); deterministic Python functions perform *all* actual file operations.

---

## 1. Requirements Analysis

### 1.1 Functional Requirements
- **Local Natural-Language Automation:** Accept plain-language instructions from the user within a selected project directory and translate them via a local Ollama model into a validated JSON operation request.
- **Multi-Format Deterministic File Operations:** Support ~25–30 reliable, well-tested operations across five categories:
  - **Word (`.docx`):** Merge documents, extract text, count words/paragraphs, search text, replace text, create document from text.
  - **Excel (`.xlsx`):** Read contents, remove duplicate rows, sort rows, filter rows, add/remove columns, compute aggregates (`sum`, `avg`, `min`, `max`), format headers/cells, generate data summary.
  - **PDF (`.pdf`):** Merge PDFs, extract text, count pages, split into individual pages, extract selected pages, search text, convert images into PDF.
  - **Images (`.png`, `.jpg`/`.jpeg`, `.webp`, `.bmp`, `.tiff`):** Convert formats, merge images into PDF, resize/rotate, get dimensions, create thumbnails.
  - **File Management:** List directory files, find by extension/name, identify duplicate files by cryptographic hash, rename files, organize files into folders.
- **Read vs. Write Execution Policy:**
  - **Read-only operations** execute immediately after schema and path validation.
  - **Write operations** pause and display a **Confirmation Panel** showing the operation, target files, proposed output path(s), and save/alternative choices before any disk mutation occurs.
- **Clarification & Error Handling:** Request user clarification when instructions are ambiguous or missing required files/parameters; surface actionable, human-readable errors when validation or execution fails.
- **Desktop GUI & History:** Provide a PySide6 interface with project directory selection, file browser, natural-language prompt input, operation status indicator, confirmation panel, output/result viewer, and operation history log.

### 1.2 Non-Functional Requirements
- **Privacy & Offline Operation:** Zero external network calls once Python dependencies and Ollama model weights are installed locally. Only minimal file metadata (not raw sensitive file contents) is sent to the local LLM for intent routing.
- **Responsiveness:** LLM inference and file processing must execute on background worker threads so the PySide6 UI event loop never freezes.
- **Extensibility:** Adding a new operation must only require writing a deterministic tool function, defining its Pydantic parameter model, and registering it in the Operation Registry.
- **Auditability:** Every request, validation outcome, confirmation decision, execution result, and error must be logged locally.

### 1.3 Hard Safety & Security Constraints
1. **No Arbitrary Code Execution:** Never invoke `eval()`, `exec()`, dynamic `import`, `subprocess` shell commands, PowerShell, or arbitrary model-generated Python.
2. **Strict Operation Allowlist:** Only operations explicitly registered in `OperationRegistry` may run; unknown or hallucinated intent names are rejected immediately.
3. **Directory Sandboxing:** All input and output paths must resolve canonically inside the user-selected project root (blocking `../` traversal, absolute path escapes, null bytes, and symlink escapes).
4. **Collision-Safe Output & Backups:** Never silently overwrite existing files; resolve naming collisions safely or create pre-write backups when overwrite is explicitly chosen.
5. **Fail-Closed Validation:** Invalid JSON, schema mismatches, missing parameters, or mismatched `read`/`write` classifications fail safely without touching the filesystem.

---

## 2. Complete System Architecture

DeskPilot uses a **6-layer modular architecture** separating UI, LLM intent extraction, deterministic validation, safety enforcement, file execution, and persistence.

```mermaid
flowchart TD
    User["User (PySide6 Desktop GUI)"] -->|"1. Selects project dir + enters NL instruction"| UI["Presentation Layer (ui/)"]
    UI -->|"2. Dispatches request to worker"| ExecMgr["Application Layer (ExecutionManager)"]
    ExecMgr -->|"3. Scans bounded metadata"| Scanner["FileScanner (core/file_scanner.py)"]
    Scanner -->|"4. File metadata list"| ExecMgr
    ExecMgr -->|"5. Prompt + metadata"| LLMClient["Local LLM Engine (OllamaClient)"]
    LLMClient -->|"6. Raw JSON response"| Parser["IntentParser (core/intent_parser.py)"]
    Parser -->|"7. Parsed JSON dict"| Validator["Validator + OperationRegistry"]
    Validator -->|"8. Rejects invalid / unknown"| UI
    Validator -->|"9. Requests missing info"| UI
    Validator -->|"10. Validated OperationRequest + PathValidator"| Gate{"Read or Write?"}
    Gate -->|"Read-only"| Tools["Deterministic Tools (operations/)"]
    Gate -->|"Write"| Confirm["ConfirmationManager + ConfirmationPanel"]
    Confirm -->|"User cancels"| UI
    Confirm -->|"User approves + save choice"| Backup["Output & BackupManager (safety/)"]
    Backup -->|"Safe output target / backup"| Tools
    Tools -->|"11. Writes inside project dir / returns result"| ExecMgr
    ExecMgr -->|"12. Records audit entry"| Logs["Logging & History (logs/)"]
    ExecMgr -->|"13. Updates UI result & file browser"| UI
```

### Architectural Boundaries
- **LLM Boundary:** `OllamaClient` + `IntentParser` have zero filesystem write access and zero knowledge of Python function objects. They only consume sanitized metadata and emit JSON.
- **Validation Boundary:** `Validator` + `PathValidator` sit as a mandatory gate between the LLM output and `ExecutionManager`. No tool function can be invoked without passing both Pydantic schema validation and path sandboxing.
- **Execution Boundary:** Tool modules (`operations/*.py`) are pure deterministic Python functions taking validated `Path` objects and typed parameters—completely decoupled from PySide6 and Ollama, making them independently testable with `pytest`.

---

## 3. Module Responsibilities & Data Flow

### 3.1 Module Breakdown

| Layer | Module | Responsibility |
| :--- | :--- | :--- |
| **Entry & Config** | `main.py` | Application bootstrap, logging initialization, dependency wiring, launches PySide6 `QApplication`. |
| | `config.py` | Central settings: Ollama base URL (`http://localhost:11434`), default model tag, request timeouts, max metadata items, supported extensions, backup folder name, log paths. |
| **Presentation (`ui/`)** | `ui/main_window.py` | Top-level window, project directory picker, instruction input bar, background worker signals/slots, status bar, result output pane. |
| | `ui/file_browser.py` | Live tree/list view of files inside the selected project directory; refreshes after write operations. |
| | `ui/confirmation_panel.py` | Modal/docked panel displaying write action details: operation name, input files, proposed output path, collision warnings, save alternatives (new filename / overwrite with backup / custom name), Approve/Cancel buttons. |
| | `ui/history_panel.py` | Displays chronological execution history (timestamp, instruction, intent, read/write badge, status, output path). |
| **Core (`core/`)** | `core/llm_client.py` | HTTP client to local Ollama API (`/api/chat` or `/api/generate`), enforces local-only host, requests JSON format, handles timeouts and connection errors offline-gracefully. |
| | `core/file_scanner.py` | Scans the selected project directory (with depth/count limits and ignore rules for `.git`, `.venv`, hidden backups) to build lightweight metadata (`relative_path`, `extension`, `size_bytes`, `modified_at`) for LLM context. |
| | `core/intent_parser.py` | Constructs system + user prompts with the allowlisted operations catalog and project metadata; extracts and parses raw JSON from the LLM response (handling accidental markdown fences safely). |
| | `core/operation_registry.py` | Static allowlist mapping canonical `intent` strings to `OperationSpec` metadata (description, `read`/`write` classification, parameter Pydantic schema, callable handler). |
| | `core/validator.py` | Validates parsed JSON against `IntentEnvelope`, verifies `intent` exists in `OperationRegistry`, validates `parameters` against the operation's Pydantic schema, enforces registry-authoritative `operation_type` & `requires_confirmation`, and delegates path checks to `PathValidator`. |
| | `core/output_manager.py` | Computes safe output paths inside the project directory, generates collision-safe filenames (`report_merged_1.pdf`), formats structured `ExecutionResult` objects. |
| | `core/execution_manager.py` | Orchestrates the 11-step workflow, coordinates background execution, triggers read operations directly, routes write operations through `ConfirmationManager`, invokes pre-write backups, runs the registered handler, and logs results. |
| **Safety (`safety/`)** | `safety/path_validator.py` | Canonicalizes `project_root` and all target paths; blocks `..` traversal, external absolute paths, null bytes, symlink escapes, and protected internal folders. |
| | `safety/confirmation.py` | Builds structured `ConfirmationRequest` payloads (including human-readable preview & save-mode alternatives) and verifies an explicit user `ConfirmationDecision` token before allowing any write handler to execute. |
| | `safety/backup_manager.py` | Creates timestamped pre-write backups inside a hidden project subfolder (e.g., `.deskpilot_backups/`) whenever a user explicitly chooses to overwrite or modify files in place. |
| **Operations (`operations/`)** | `operations/word_tools.py` | Deterministic `python-docx` functions for `.docx` operations. |
| | `operations/excel_tools.py` | Deterministic `openpyxl` (and `pandas` where appropriate) functions for `.xlsx` operations. |
| | `operations/pdf_tools.py` | Deterministic `pypdf` functions for `.pdf` operations. |
| | `operations/image_tools.py` | Deterministic `Pillow` functions for image operations. |
| | `operations/file_tools.py` | Deterministic `pathlib`/`shutil`/`hashlib` functions for directory listing, search, hashing, renaming, and folder organization. |
| **Logging** | `core/logger.py` (or `logging_config.py`) + `logs/` | Rotating file logs (app events, validation failures, execution audit trail) + structured JSONL operation history. |

### 3.2 End-to-End Data Flow (11 Workflow Steps)
1. **Directory Selection:** User selects a folder in `MainWindow` -> `PathValidator` sets `project_root` -> `FileBrowser` and `FileScanner` index files inside `project_root`.
2. **Instruction Input:** User enters a plain-language instruction (e.g., *"Merge report1.pdf and report2.pdf into summary.pdf"*).
3. **Context Assembly & LLM Call (Background Thread):** `FileScanner` collects bounded file metadata -> `IntentParser` formats the prompt with the `OperationRegistry` schema -> `OllamaClient` calls local Ollama.
4. **JSON Parsing:** `IntentParser` extracts JSON from Ollama's output. Malformed JSON immediately returns a structured error to the UI (no retry-execute of code).
5. **Strict Validation:** `Validator` checks:
   - Envelope matches `IntentEnvelope`.
   - If `clarification_needed == True`, short-circuit and display `clarification_question` to the user.
   - `intent` exists in `OperationRegistry`.
   - `parameters` pass the operation's specific Pydantic model.
   - All `files` and output filenames pass `PathValidator` against `project_root`.
6. **Permission Classification:** `ExecutionManager` reads `OperationSpec.operation_type` from the **registry** (ignoring any conflicting `operation_type` or `requires_confirmation: false` emitted by the LLM).
7. **Read-Only Fast Path:** If `read`, `ExecutionManager` invokes the registered Python function directly in the worker thread and returns `ExecutionResult` to `MainWindow`.
8. **Write Confirmation Gate:** If `write`, `ConfirmationManager` generates a `ConfirmationRequest` (preview, affected paths, collision check, save options) and emits it to `ConfirmationPanel`. Execution halts until the user clicks **Approve** (with chosen save option) or **Cancel**.
9. **Backup & Safe Output Resolution:** Upon approval, `OutputManager` resolves the final collision-safe or user-confirmed target path; `BackupManager` snapshots any file being overwritten or modified in place.
10. **Deterministic Execution:** `ExecutionManager` dispatches the validated inputs to the single static Python handler from `OperationRegistry`.
11. **Result & Audit:** `ExecutionManager` records the outcome in `logs/` and `HistoryPanel`, refreshes `FileBrowser`, and displays success or a clear error message in `MainWindow`.

---

## 4. JSON Schema & Operation Registry

### 4.1 LLM Communication JSON Contract
The local LLM must always return a single JSON object adhering to this contract:

```json
{
  "intent": "string",
  "operation_type": "read | write",
  "files": ["relative/path/to/file"],
  "parameters": {},
  "requires_confirmation": true,
  "clarification_needed": false,
  "clarification_question": null
}
```

#### Pydantic Envelope & Validation Rules
- **`IntentEnvelope` constraints:**
  - `intent`: `str | None` (required non-empty unless `clarification_needed=True`).
  - `operation_type`: `Literal["read", "write"]`.
  - `files`: `list[str]` (relative paths within `project_root`, no duplicates when disallowed).
  - `parameters`: `dict[str, Any]` (subsequently parsed into an operation-specific `BaseModel` with `ConfigDict(extra="forbid")`).
  - `requires_confirmation`: `bool`.
  - `clarification_needed`: `bool` (default `False`).
  - `clarification_question`: `str | None` (required if `clarification_needed=True`).
- **Fail-closed rules:**
  1. Reject invalid or non-JSON responses.
  2. Reject any `intent` not in `OperationRegistry`.
  3. Trigger clarification prompt if required files or parameters are missing or ambiguous.
  4. Override/reject if LLM `operation_type` disagrees with the registry's `OperationSpec.operation_type` (registry is always authoritative).
  5. Enforce `requires_confirmation = True` for every `write` operation regardless of LLM output.

### 4.2 Operation Registry Design

Each registered operation is defined declaratively as an `OperationSpec`:
- `name: str` — Canonical allowlisted intent ID (e.g., `"merge_pdfs"`).
- `category: Literal["word", "excel", "pdf", "image", "file"]`
- `operation_type: Literal["read", "write"]`
- `description: str` — Short description injected into the LLM system prompt.
- `param_schema: type[BaseModel]` — Strict Pydantic model for `parameters`.
- `file_rules: FileValidationRule` — Min/max file count, allowed extensions, existence requirement.
- `handler: Callable[[OperationContext, ValidatedArgs], ExecutionResult]` — Static Python function reference.

#### Initial Allowlisted Operations Catalog (Section 5 Mapping)

| Category | Canonical `intent` | Description | Type | Key Parameters & Files |
| :--- | :--- | :--- | :--- | :--- |
| **Word** | `merge_docx` | Merge multiple Word documents | `write` | `files` (>=2 `.docx`), `output_filename` |
| | `extract_docx_text` | Extract document text | `read` | `files` (1 `.docx`), `include_tables` (opt) |
| | `count_docx_stats` | Count words and paragraphs | `read` | `files` (1 `.docx`) |
| | `search_docx_text` | Search for specific text | `read` | `files` (>=1 `.docx`), `query`, `case_sensitive` |
| | `replace_docx_text` | Replace specific text | `write` | `files` (1 `.docx`), `find_text`, `replace_text`, `output_filename` (opt) |
| | `create_docx` | Create a new document from text | `write` | `title` (opt), `content` (or source `.txt`), `output_filename` |
| **Excel** | `read_xlsx` | Read spreadsheet contents | `read` | `files` (1 `.xlsx`), `sheet_name` (opt), `max_rows` (opt) |
| | `remove_xlsx_duplicates` | Remove duplicate rows | `write` | `files` (1 `.xlsx`), `sheet_name` (opt), `subset_columns` (opt), `output_filename` (opt) |
| | `sort_xlsx_rows` | Sort rows by column | `write` | `files` (1 `.xlsx`), `column`, `ascending`, `sheet_name` (opt), `output_filename` (opt) |
| | `filter_xlsx_rows` | Filter rows | `read` | `files` (1 `.xlsx`), `column`, `operator`, `value`, `sheet_name` (opt) |
| | `modify_xlsx_columns` | Add or remove columns *(see Ambiguity #4)* | `write` | `files` (1 `.xlsx`), `action` (`add`/`remove`), `column_name`, `default_value` (opt), `output_filename` (opt) |
| | `aggregate_xlsx` | Calculate sum, average, min, max | `read` | `files` (1 `.xlsx`), `column`, `metrics`, `sheet_name` (opt) |
| | `format_xlsx_cells` | Format headers and cells | `write` | `files` (1 `.xlsx`), `bold_header`, `auto_width`, `fill_color` (opt), `output_filename` (opt) |
| | `summarize_xlsx` | Generate a data summary | `read` | `files` (1 `.xlsx`), `sheet_name` (opt) |
| **PDF** | `merge_pdfs` | Merge multiple PDFs | `write` | `files` (>=2 `.pdf`), `output_filename` |
| | `extract_pdf_text` | Extract text | `read` | `files` (1 `.pdf`), `pages` (opt) |
| | `count_pdf_pages` | Count pages | `read` | `files` (>=1 `.pdf`) |
| | `split_pdf` | Split PDF into individual pages | `write` | `files` (1 `.pdf`), `output_dir` (opt), `prefix` (opt) |
| | `extract_pdf_pages` | Extract selected pages | `write` | `files` (1 `.pdf`), `pages` (list/range), `output_filename` |
| | `search_pdf_text` | Search for text | `read` | `files` (>=1 `.pdf`), `query`, `case_sensitive` |
| | `images_to_pdf` | Convert/merge images into PDF *(see Ambiguity #4)* | `write` | `files` (>=1 image), `output_filename` |
| **Images** | `convert_image_format` | Convert image formats | `write` | `files` (>=1 image), `target_format`, `output_dir` (opt) |
| | `resize_or_rotate_image` | Resize or rotate images | `write` | `files` (>=1 image), `width`/`height`/`angle`, `output_filename` (opt) |
| | `get_image_dimensions` | Get image dimensions | `read` | `files` (>=1 image) |
| | `create_thumbnails` | Create thumbnails | `write` | `files` (>=1 image), `max_size`, `output_dir` (opt) |
| **File Mgmt** | `list_files` | List files in directory | `read` | `subpath` (opt), `recursive` (opt) |
| | `find_files` | Find files by extension or name | `read` | `pattern` (opt), `extension` (opt) |
| | `find_duplicate_files` | Identify duplicate files using hashes | `read` | `subpath` (opt), `recursive` (opt) |
| | `rename_files` | Rename files | `write` | `files` (>=1), `new_names` or `prefix`/`suffix`/`find_replace` |
| | `organize_files` | Organize files into folders | `write` | `strategy` (`by_extension`/`by_date`), `files` (opt) |

*(30 distinct operations total; `merge_images_to_pdf` from the Images table and `convert images into PDF` from the PDF table map cleanly to `images_to_pdf` unless kept separate—flagged in Section 9.)*

---

## 5. Read/Write Permission & Safety System

### 5.1 Permission Enforcement Matrix
1. **Immutable Registry Classification:** Every `OperationSpec` declares `operation_type: "read" | "write"`. The LLM cannot downgrade a `write` operation to `read`.
2. **Read Path:**
   - Executed only after `IntentEnvelope`, `param_schema`, `FileValidationRule`, and `PathValidator` succeed.
   - Tool functions open files in read-only mode (`r`/`rb`) and return structured display data (text, tables, counts, hash groups).
3. **Write Path (Mandatory Confirmation Token):**
   - `ExecutionManager` cannot invoke a `write` handler directly without a `ConfirmationDecision(approved=True)` produced by `ConfirmationManager` from user interaction in `ConfirmationPanel`.
   - `ConfirmationPanel` presents:
     - Operation description & classification badge (`WRITE`)
     - Exact source file(s)
     - Computed destination path(s)
     - Warning banner if destination already exists
     - **Save Choice / Alternatives:**
       1. *Save as new file (collision-safe auto-suffix, default)*
       2. *Overwrite existing file (creates automatic backup first)*
       3. *Rename output target before executing*
     - Explicit **Approve** and **Cancel** actions.

### 5.2 Directory Sandboxing (`PathValidator`)
Every path (input file, output filename, target folder) passes through `PathValidator`:
1. Reject empty strings, null bytes (`\x00`), and control characters.
2. Reject path components targeting protected internal/VCS directories (`.git`, `.deskpilot_backups`, `.venv`).
3. Reject raw absolute paths outside `project_root` (even if supplied by LLM).
4. Resolve `candidate = (project_root / user_or_llm_path).resolve(strict=must_exist)`.
5. Verify `candidate.is_relative_to(project_root.resolve(strict=True))` — this defeats `../` traversal **and** symlink escapes pointing outside `project_root`.
6. Enforce expected file extensions per operation (e.g., `merge_pdfs` refuses `.docx` or `.exe`).

### 5.3 Collision-Safe Output & Backup Handling
- **Default rule:** Output paths never silently clobber an existing file. `OutputManager` generates `stem_1.ext`, `stem_2.ext`, etc. if a target exists and overwrite was not explicitly selected.
- **In-place / Explicit Overwrite:** Before modifying or overwriting an existing file, `BackupManager` copies the original file to `<project_root>/.deskpilot_backups/<timestamp>_<original_name>` (or records a rename/move manifest for rollback visibility).

---

## 6. Proposed Project Directory Structure

Aligned with Section 7 of the specification, adding only `core/output_manager.py` and `core/logger.py` to satisfy the Phase 1 module list cleanly:

```text
DeskPilot/
├── main.py
├── config.py
├── requirements.txt
├── README.md
├── core/
│   ├── __init__.py
│   ├── llm_client.py
│   ├── intent_parser.py
│   ├── validator.py
│   ├── operation_registry.py
│   ├── file_scanner.py
│   ├── output_manager.py
│   ├── execution_manager.py
│   └── logger.py
├── operations/
│   ├── __init__.py
│   ├── word_tools.py
│   ├── excel_tools.py
│   ├── pdf_tools.py
│   ├── image_tools.py
│   └── file_tools.py
├── safety/
│   ├── __init__.py
│   ├── path_validator.py
│   ├── confirmation.py
│   └── backup_manager.py
├── ui/
│   ├── __init__.py
│   ├── main_window.py
│   ├── confirmation_panel.py
│   ├── file_browser.py
│   └── history_panel.py
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_word.py
│   ├── test_excel.py
│   ├── test_pdf.py
│   ├── test_images.py
│   ├── test_file_tools.py
│   ├── test_validator.py
│   ├── test_security.py
│   └── test_llm_integration.py
├── workspace/          # Sample/default local workspace (gitignored user files)
└── logs/               # Runtime logs & operation history (gitignored)
```

---

## 7. Dependencies & Compatibility Analysis

### 7.1 Required Packages
| Package | Purpose | Notes |
| :--- | :--- | :--- |
| `PySide6` | Desktop GUI | Qt6 widgets, `QThreadPool`/`QRunnable` for async worker execution |
| `pydantic>=2.0` | JSON & parameter validation | Strict schema enforcement (`extra="forbid"`) |
| `httpx` (or `requests` / `ollama`) | Local Ollama HTTP API | `httpx` gives clean timeouts and zero hidden cloud behavior |
| `python-docx` | Word `.docx` tools | Supports `.docx` only (not legacy `.doc`) |
| `openpyxl` | Excel `.xlsx` read/write/styling | Primary engine for cell formatting, formulas, sheets |
| `pandas` (optional/targeted) | Tabular aggregation/filtering | Useful for `summarize_xlsx` / `filter_xlsx_rows`; can be optional if `openpyxl` covers all needs cleanly |
| `pypdf` | PDF merge/split/text extraction | Pure-Python; handles standard text PDFs |
| `Pillow` | Image resize/rotate/convert/PDF | Handles PNG, JPEG, WEBP, BMP, TIFF, PDF export |
| `pytest` | Test framework | Unit, security, and mocked integration tests |

### 7.2 Environment & Compatibility Issues Observed
1. **Local Python Version Mismatch (`3.14.4` vs `3.11/3.12`):**
   - Checking the current environment showed `python3` resolves to **Python `3.14.4`**, with no `python3.11` or `python3.12` on `PATH` (`/opt/homebrew/bin/brew` is available).
   - **Risk:** `PySide6`, `pydantic-core`, `Pillow`, and especially `pandas` frequently lag in prebuilt wheel support on bleeding-edge Python (`3.14`), which can cause `pip install` build failures on macOS. Section 2 explicitly recommends **Python 3.11 or 3.12**.
   - **Mitigation:** Create the project virtual environment using Python 3.12 (e.g., via Homebrew `python@3.12`) before installing dependencies.
2. **Ollama Runtime Not Found on Current PATH:**
   - `ollama` was not found in the current PATH. DeskPilot requires Ollama installed locally, running on `127.0.0.1:11434`, and a quantized instruction model pulled (e.g., `qwen2.5:3b`).
   - **Mitigation:** `OllamaClient` must include a clear startup/pre-flight health check that differentiates *"Ollama server not running"*, *"Model not pulled yet"*, and *"Request timed out"* without crashing the GUI.
3. **Small Quantized Model JSON Reliability:**
   - 3B quantized models occasionally wrap JSON in markdown fences (` ```json ... ``` `), include trailing prose, or hallucinate filenames slightly differently from exact disk names.
   - **Mitigation:** Use Ollama's `format` parameter (JSON Schema / `"json"` mode) where supported, strip fences safely in `IntentParser` without executing code, and reject/clarify non-existent paths rather than guessing silently.
4. **Document Format & Content Limitations:**
   - **Scanned / Image-only PDFs:** `pypdf` extracts embedded text streams only (no OCR). `extract_pdf_text` must report `"0 extractable text characters (PDF may be scanned/image-based)"` clearly.
   - **Encrypted PDFs / Protected DOCX/XLSX:** Must raise clean validation/execution errors rather than crashing.
   - **Legacy Office formats (`.doc`, `.xls`):** Not supported by `python-docx` / `openpyxl`; `FileValidationRule` must reject them explicitly with an informative message.
5. **macOS Filesystem Case-Insensitivity & Threading:**
   - macOS APFS is typically case-insensitive by default while Linux is case-sensitive. Path comparisons should rely on `Path.resolve()` rather than raw string equality.
   - All `PySide6` UI updates must happen strictly on the main Qt thread via signals/slots (`QObject` signals from worker threads).

---

## 8. Milestones & Testing Strategy

### 8.1 Phased Implementation Milestones
- **Milestone 1 — Core Foundation, Safety & Validation:**
  - `config.py`, `core/logger.py`, `safety/path_validator.py`, `safety/backup_manager.py`, `core/output_manager.py`, `core/operation_registry.py`, `core/validator.py`, `safety/confirmation.py`.
  - Gate: `test_validator.py` and `test_security.py` pass 100%.
- **Milestone 2 — Deterministic File Operation Engines:**
  - `operations/file_tools.py`, `pdf_tools.py`, `image_tools.py`, `word_tools.py`, `excel_tools.py`, registered into `OperationRegistry`.
  - Gate: `test_word.py`, `test_excel.py`, `test_pdf.py`, `test_images.py`, `test_file_tools.py` pass with fixture files in `tmp_path`.
- **Milestone 3 — Local LLM Integration & Orchestration:**
  - `core/file_scanner.py`, `core/llm_client.py`, `core/intent_parser.py`, `core/execution_manager.py`.
  - Gate: `test_llm_integration.py` passes with mocked Ollama responses (and optional live Ollama smoke test).
- **Milestone 4 — PySide6 Desktop GUI:**
  - `ui/main_window.py`, `ui/file_browser.py`, `ui/confirmation_panel.py`, `ui/history_panel.py`, `main.py`.
  - Gate: Manual + automated controller/UI verification of both read-only immediate execution and write-confirmation flow.
- **Milestone 5 — End-to-End Evaluation & Documentation:**
  - Offline end-to-end verification across all 5 file categories, accuracy/latency check against representative plain-language prompts, finalized `README.md` and `requirements.txt`.

### 8.2 Testing Strategy
1. **Unit Tests (Deterministic Operations):** Every tool tested against programmatically generated `.docx`, `.xlsx`, `.pdf`, and image fixtures using `pytest` `tmp_path` (no shared mutable test state).
2. **Security & Adversarial Tests (`test_security.py`):**
   - `../` path traversal, absolute path outside `project_root`, symlink pointing to `/etc/passwd` or outside directory.
   - LLM attempting unknown `intent`, `eval(...)` strings in parameters, or setting `"operation_type": "read"` / `"requires_confirmation": false` on a `write` operation (`merge_pdfs`, `rename_files`, etc.).
   - Executing a `write` operation without a valid `ConfirmationDecision` must raise a `PermissionError` / `ConfirmationRequiredError`.
   - Overwrite protection: verify collision-safe naming by default and backup creation when overwrite is explicitly approved.
3. **LLM Mocking vs. Live Evaluation:**
   - Default `pytest` suite mocks `OllamaClient` so CI and offline runs are fast and 100% deterministic.
   - An opt-in marker (`@pytest.mark.ollama`) runs live prompt-to-JSON accuracy checks against the local Ollama model when available.

---

## 9. Ambiguities & Open Decisions (Before Proceeding)

Please review and clarify/confirm the following items before we begin coding:

1. **Python Environment (`3.12` vs `3.14`):** Your machine currently has `Python 3.14.4` on `PATH`, while the spec recommends `3.11` or `3.12`. Should we install `python@3.12` via Homebrew for the project `.venv` to avoid `PySide6`/`pandas` wheel issues?
2. **Default Ollama Model:** Which specific Ollama model tag should be configured as default in `config.py` (e.g., `qwen2.5:3b` or `qwen2.5:3b-instruct-q4_K_M`)?
3. **Write Confirmation Save Choices:** When a target file already exists, should the confirmation panel offer **(a) Save as new auto-suffixed file (default)**, **(b) Overwrite with automatic `.deskpilot_backups/` backup**, and **(c) Custom filename**? And for `rename_files` / `organize_files`, is logging a reversible move manifest sufficient alongside confirmation?
4. **Operation Granularity in Section 5:**
   - Should *"Convert images into PDF"* (PDF table) and *"Merge images into PDF"* (Images table) be unified as a single `images_to_pdf` operation?
   - Should *"Add or remove columns"* (Excel) be two separate operations (`add_xlsx_column`, `remove_xlsx_column`) or one operation with an `action` parameter?
   - For *"Create a new document from text"* (Word), should it accept inline text from the prompt, a `.txt` file in the project directory, or both?
5. **LLM Metadata Privacy Boundary:** Confirm that `FileScanner` should pass *only* file metadata (relative path, extension, size, modified timestamp) to Ollama—never file contents—unless a future phase explicitly opts in.
6. **History Persistence:** Should `HistoryPanel` persist operation history across app restarts (e.g., `logs/history.jsonl`) or keep session-only history in the UI while writing full logs to `logs/`?
