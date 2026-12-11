<div align="center">

# A Progress Report
*Of*  
**Project**  
*On*

# DeskPilot – Privacy Preserving Offline File Automation Using Local Language Models

Submitted in partial fulfilment of the requirement for the award of the degree of  
**BACHELOR OF TECHNOLOGY**  
IN  
**COMPUTER SCIENCE & ENGINEERING**

*Under the Guidance of*  
**Dr. Akansha Gupta**  
Professor  
**Project Team ID:** MP2026CSE58

**Submitted By**

| Name | Enrollment No. |
| :--- | :--- |
| Naman Kumar | GE-232023472 |
| Abhishek Sharma | GE-232023744 |
| Anshika Rawat | GE-232023841 |

**DEPARTMENT OF COMPUTER SCIENCE & ENGINEERING**  
**GRAPHIC ERA DEEMED TO BE UNIVERSITY**  
**DEHRADUN**  
**DECEMBER 2026**

</div>

---

## CERTIFICATE

This is to certify that the project report entitled **“DeskPilot – Privacy Preserving Offline File Automation Using Local Language Models”** is being submitted by **Naman Kumar (GE-232023472)**, **Abhishek Sharma (GE-232023744)**, and **Anshika Rawat (GE-232023841)** for the partial fulfillment of the requirement for the award of the degree of **B. Tech-CSE** in Department of Computer Science & Engineering, Graphic Era Deemed to be University, Dehradun, and is a record of their own work carried out under my supervision. The matter embodied in the report has not been submitted in any other university or institution for the award of any degree.

**Dr. Akansha Gupta**  
Professor  
Department of Computer Science and Engineering,  
Graphic Era Deemed to be University, Dehradun, India.

---

## DECLARATION

We hereby declare that the project report entitled **“DeskPilot – Privacy Preserving Offline File Automation Using Local Language Models”** is being submitted for the partial fulfillment of the requirement for the award of the degree of **B. Tech-CSE** in Department of Computer Science & Engineering, Graphic Era Deemed to be University, Dehradun, is our original work and has not been submitted to any other university or institution for the award of any degree or diploma.

| Name | Enrollment No. | Signature |
| :--- | :--- | :--- |
| Naman Kumar | GE-232023472 | ______________________ |
| Abhishek Sharma | GE-232023744 | ______________________ |
| Anshika Rawat | GE-232023841 | ______________________ |

---

## TABLE OF CONTENTS

| S.No. | Content |
| :---: | :--- |
| — | Abstract |
| 1. | Introduction |
| 2. | Literature Review |
| 3. | Problem Statement & Objectives |
| 4. | Methodology |
| 5. | Result and Discussion |
| 6. | Future Work Plan |
| 7. | Conclusion |
| — | References |

---

## Abstract

Routine desktop file tasks—such as merging Word or PDF documents, deduplicating and formatting Excel spreadsheets, converting or resizing images, and organizing local directories—are repetitive yet still require manual effort or reliance on large, cloud-hosted language models. Sending personal or organizational documents to external servers raises data-privacy concerns, while invoking cloud-scale models for simple file operations incurs disproportionate compute and monetary overhead. **DeskPilot** is a privacy-preserving, locally deployable desktop AI assistant that uses a small, instruction-tuned language model served locally via Ollama strictly to interpret plain-language user instructions into a validated JSON intent, while deterministic Python functions perform all actual file operations entirely offline.

The system follows a **6-layer modular architecture** separating the PySide6 presentation layer, application orchestration (`ExecutionManager`), core LLM intent parsing and validation (`OllamaClient`, `IntentParser`, `OperationRegistry`, `Validator`), safety enforcement (`PathValidator`, `ConfirmationManager`, `BackupManager`), deterministic file-operation modules (`operations/`), and rotating UTF-8 logging and audit history (`logs/`). During the present reporting period (**Phases 1 to 3**), the literature was reviewed, the system architecture and 30-operation allowlist were finalized, and the foundational environment, configuration (`config.py`), startup diagnostics (`core/diagnostics.py`), rotating logging (`core/logger.py`), minimal PySide6 diagnostic shell (`ui/main_window.py`), localhost-only Ollama HTTP client (`core/llm_client.py`), and strict JSON intent parser (`core/intent_parser.py`) were implemented and verified with mocked unit tests. Implementation of the safety sandboxing layer (`safety/`), the deterministic file-operation handlers (`operations/`), the orchestration layer (`ExecutionManager`), the full interactive desktop UI, and live offline evaluation form the next phase of the work.

---

## Chapter 1: Introduction

### 1.1 Background

Everyday computer usage across academic, administrative, and engineering workflows involves repetitive file-handling tasks: merging multiple PDF reports, extracting text from Word documents, removing duplicate rows or computing column aggregates in Excel workbooks, converting image formats, and organizing cluttered directories. Although each operation is conceptually straightforward, performing them manually requires switching across multiple specialized applications and repeating tedious steps.

Recent advances in language models allow users to express such tasks in plain language. However, mainstream AI assistants route user prompts and document contents to cloud-hosted large language models (LLMs). For routine desktop file management, this introduces two practical drawbacks: sensitive files leave the local machine, and large general-purpose models consume disproportionate compute for predictable, well-bounded tasks.

### 1.2 Motivation

Most everyday file operations follow predictable, well-defined patterns. Rather than allowing a large cloud model to generate arbitrary scripts or directly manipulate files, a compact local model can be restricted to a single responsibility: **intent parsing**. When a small language model (SLM) translates natural language into a structured JSON request selected from an explicit allowlist, deterministic Python libraries (`python-docx`, `openpyxl`, `pypdf`, `Pillow`, `pathlib`) can execute the operation reliably, reproducibly, and completely offline. Furthermore, separating read-only operations from write operations through an explicit user confirmation gate and pre-write backup mechanism prevents accidental data loss.

### 1.3 Local Small Language Models & Intent Parsing

Recent research demonstrates that small language models (SLMs) are well suited for narrow, repetitive agentic workflows when paired with constrained output generation and deterministic tools [5]–[9]. By serving a quantized local model (such as `qwen2.5:3b`) through Ollama [15] on the local loopback interface (`localhost`), DeskPilot keeps all prompts, file metadata, and file contents strictly on the user's device. Combined with strict Pydantic schema validation, path sandboxing, and anti-code-injection checks, the LLM never executes code or touches the filesystem directly.

### 1.4 Overview of the Proposed System

DeskPilot is structured as a **6-layer modular desktop application** built with Python and PySide6. The user selects a project workspace directory and enters a plain-language instruction. Bounded file metadata (never raw file contents) is passed with the allowlisted operation catalog to the local Ollama model. The returned JSON is parsed, validated against `IntentEnvelope` and `OPERATION_REGISTRY`, and checked for path and parameter safety. Read-only operations execute immediately, whereas write operations pause at a confirmation gate with collision-safe output resolution and pre-write backups before invoking the deterministic Python handler.

```mermaid
flowchart TD
    User["User (PySide6 Desktop GUI)"] -->|"1. Selects workspace + enters NL instruction"| UI["Presentation Layer (ui/)"]
    UI -->|"2. Dispatches request"| ExecMgr["Application Layer (ExecutionManager)"]
    ExecMgr -->|"3. Scans bounded metadata"| Scanner["FileScanner (core/file_scanner.py)"]
    Scanner -->|"4. Metadata list (max 50 items)"| ExecMgr
    ExecMgr -->|"5. Prompt + metadata"| LLMClient["Local LLM Client (core/llm_client.py)"]
    LLMClient -->|"6. Raw JSON response"| Parser["IntentParser (core/intent_parser.py)"]
    Parser -->|"7. Parsed dict"| Validator["Validator + OperationRegistry"]
    Validator -->|"8. Rejects invalid / unsafe"| UI
    Validator -->|"9. Requests clarification"| UI
    Validator -->|"10. Validated Intent + PathValidator"| Gate{"Read or Write?"}
    Gate -->|"Read-only"| Tools["Deterministic Tools (operations/)"]
    Gate -->|"Write"| Confirm["ConfirmationManager + ConfirmationPanel"]
    Confirm -->|"User cancels"| UI
    Confirm -->|"User approves"| Backup["OutputManager + BackupManager (safety/)"]
    Backup -->|"Safe path / backup"| Tools
    Tools -->|"11. Executes & returns result"| ExecMgr
    ExecMgr -->|"12. Writes audit log"| Logs["Logging & History (logs/)"]
    ExecMgr -->|"13. Updates UI & file browser"| UI
```
*Fig. 1.1 Block diagram of the proposed DeskPilot 6-layer system architecture.*

### 1.5 Organisation of the Report

The remainder of this report is organised as follows. Chapter 2 reviews the literature on desktop automation agents, small language models, on-device function calling, and edge inference, and identifies the research gap. Chapter 3 states the problem and lists the objectives. Chapter 4 presents the finalised system architecture, module design, data structures, end-to-end workflow, structured-output fallback algorithm, and safety policy. Chapter 5 reports the work completed during Phases 1 to 3, records current implementation status (done vs. pending), and discusses key design decisions. Chapter 6 outlines the future work plan for the remaining phases, and Chapter 7 concludes the report.

---

## Chapter 2: Literature Review

### 2.1 Existing Problem

Routine desktop file tasks—merging documents, reformatting spreadsheets, or extracting text from PDFs—sit in an awkward middle ground. Traditional Robotic Process Automation (RPA) is fast and deterministic for fixed workflows, as confirmed by Průcha et al. [2], but requires rigid manual scripting and cannot interpret free-form natural language. Conversely, cloud-hosted LLM agents and GUI-driven "computer-use" agents (evaluated in OdysseyBench [3]) frequently struggle on multi-step office workflows and require sending sensitive user data to external servers [6], [7].

### 2.2 Desktop & Office Automation Agents

Zhang et al. [1] introduce **UFO2**, a Windows desktop AgentOS that improves reliability by separating high-level planning/intent from native application-specific execution primitives rather than relying solely on fragile screenshot clicking. Similarly, Zhang et al. [4] compare API-level agents with GUI-level agents and show that native/API-level control of office applications is lighter-weight and more dependable than GUI automation. DeskPilot adopts this architectural separation of intent from native execution, replacing GUI interaction with direct deterministic Python file libraries.

### 2.3 Small Language Models & On-Device Function Calling

Belcak et al. [5] argue that agentic systems performing specialized, repetitive sub-tasks do not require massive general-purpose LLMs and are better served by Small Language Models (SLMs). Surveys by Lu et al. [6] and Gupta et al. [7] reinforce the privacy, latency, and cost advantages of on-device SLMs. Recent empirical studies—including TinyLLM [8], RL-tuned SLM tool use [9], in-vehicle function-calling assistants [10], [12], and mobile SLM engineering [11]—demonstrate that compact models can reliably map natural language to structured function schemas when constrained output and deterministic fallbacks are enforced.

### 2.4 Edge Inference & Local Serving

Husom et al. [13] and Prieto and Abad [14] benchmark quantized SLMs across consumer CPU, GPU, and NPU backends, demonstrating practical latency and energy trade-offs on ordinary hardware. Serving quantized models locally via **Ollama** [15] makes local HTTP inference straightforward without cloud credentials.

### 2.5 Summary of the Review and Research Gap

No existing reviewed system combines a locally served SLM restricted strictly to schema-validated intent parsing with an RPA-style deterministic Python toolset, mandatory path sandboxing, and a write-confirmation/backup gate for offline desktop automation across Word, Excel, PDF, images, and file management.

| Work | Problem Addressed | Execution / Runtime | Offline & Privacy Preserving | Deterministic File Tools & Write Gate |
| :--- | :--- | :--- | :--- | :--- |
| **UFO2** (Zhang et al. [1]) | Multi-app Windows desktop automation | Large multimodal LLM + GUI/native APIs | No (typically cloud/heavy models) | No (OS/app-level agent actions) |
| **Průcha et al. [2]** | RPA vs. LLM computer-use agents | Traditional RPA vs. LLM GUI agent | RPA: Yes / LLM: Typically No | RPA: Yes (no NL) / LLM: No |
| **OdysseyBench** (Wang et al. [3]) | Long-horizon office workflows | LLM office agents | No | No |
| **API vs. GUI Agents** [4] | Comparing API and GUI office control | LLM + office APIs / GUI | No | Partial (no local sandboxing/backups) |
| **On-Device Function Calling** [8]–[12] | Constrained SLM tool-calling | Fine-tuned / schema-guided SLMs | Yes | Targeted at mobile/vehicle APIs, not desktop files |
| **Present Work (DeskPilot)** | Offline natural-language file automation | Local Ollama SLM (`qwen2.5:3b`) + Python | **Yes (100% loopback-only)** | **Yes (30-op allowlist + confirmation + backups)** |

*Table 2.1 Summary of the reviewed work and the present work.*

---

## Chapter 3: Problem Statement & Objectives

### 3.1 Problem Statement

Everyday computer tasks such as merging files, reformatting spreadsheet data, extracting text from PDFs, or organizing images are repetitive and simple in nature, yet automating them currently requires either manual effort, rigid RPA scripts, or cloud-hosted LLMs. Dependence on cloud models compromises user privacy—since sensitive documents or metadata leave the device—and wastes substantial compute on trivial operations. There is a clear need for a lightweight, offline desktop system that interprets natural-language instructions locally and executes file operations safely, deterministically, and transparently.

### 3.2 Objectives

1. **Local Intent-Only LLM Integration:** Configure a compact local language model via Ollama (`localhost` only) strictly to parse plain-language instructions and bounded file metadata into a structured JSON intent.
2. **Deterministic Multi-Format Toolset:** Develop reliable, testable Python tools across five categories—Word (`.docx`), Excel (`.xlsx`), PDF (`.pdf`), images, and local file management.
3. **Strict Validation & Safety Enforcement:** Enforce a static operation allowlist, Pydantic schema validation, anti-code-injection checks, workspace path sandboxing, explicit user confirmation for all write operations, and pre-write backups.
4. **Desktop GUI & Auditability:** Provide a responsive PySide6 desktop interface with workspace selection, file browsing, confirmation previews, result display, and rotating logs/history.
5. **Offline Evaluation:** Benchmark the complete system on representative file-automation tasks for intent accuracy, safety compliance, and local inference latency.

---

## Chapter 4: Methodology

### 4.1 System Architecture

DeskPilot is designed around a **6-layer architecture** (detailed in `docs/technical_architecture.md`) that enforces strict boundaries between AI reasoning and filesystem mutation:

1. **Entry & Configuration Layer (`main.py`, `config.py`):** Centralizes immutable runtime settings (`AppConfig`), enforces loopback-only Ollama URLs, and handles CLI/GUI startup modes.
2. **Presentation Layer (`ui/`):** PySide6 desktop GUI (`MainWindow`, and planned `FileBrowser`, `ConfirmationPanel`, `HistoryPanel`) running background worker threads so inference never blocks the UI.
3. **Core Intelligence & Orchestration Layer (`core/`):** `OllamaClient`, `IntentParser`, `OperationRegistry`, `Logger`, and `Diagnostics` (implemented), alongside planned `FileScanner`, `Validator`, `OutputManager`, and `ExecutionManager`.
4. **Safety Layer (`safety/`):** Planned `PathValidator`, `ConfirmationManager`, and `BackupManager` to sandbox all paths inside `project_root` and require explicit approval before any disk write.
5. **Deterministic Operations Layer (`operations/`):** Planned pure Python functions (`word_tools.py`, `excel_tools.py`, `pdf_tools.py`, `image_tools.py`, `file_tools.py`) decoupled from both PySide6 and Ollama.
6. **Logging & Persistence Layer (`logs/`):** Rotating UTF-8 application logs (`logs/deskpilot.log`) and structured JSONL execution history (`logs/history.jsonl`).

### 4.2 Module Design

| Layer / Package | Module | Responsibility | Current Status |
| :--- | :--- | :--- | :--- |
| **Entry & Config** | `main.py` | CLI flags (`--check`, `--cli`, `--strict`, `--model`), logging & diagnostics bootstrap, GUI launch | **Implemented** |
| **Entry & Config** | `config.py` | Stdlib-only `AppConfig`, env overrides, loopback URL validation (`localhost`, `127.0.0.1`, `::1`) | **Implemented** |
| **Core** | `core/logger.py` | Rotating UTF-8 file & console logging (`5 MB`, 3 backups) | **Implemented** |
| **Core** | `core/diagnostics.py` | Stdlib checks for Python version, packages, Ollama binary, local API, and model tag | **Implemented** |
| **Core** | `core/llm_client.py` | `httpx` client for `/api/tags` and `/api/chat` with adaptive structured-output fallback | **Implemented** |
| **Core** | `core/operation_registry.py` | Static 30-operation allowlist (`APPROVED_OPERATIONS`) with `read`/`write` classification | **Implemented** |
| **Core** | `core/intent_parser.py` | Prompt builder, bounded `FileMetadata`, JSON extraction, `IntentEnvelope` & injection guards | **Implemented** |
| **Core** | `core/file_scanner.py` | Workspace scanning with depth/count caps and protected-folder exclusions | **Pending** |
| **Core** | `core/validator.py` | Per-operation parameter Pydantic validation + `PathValidator` integration | **Pending** |
| **Core** | `core/output_manager.py` | Collision-safe output path resolution & `ExecutionResult` formatting | **Pending** |
| **Core** | `core/execution_manager.py` | Background 11-step workflow coordinator connecting UI, parser, safety, and tools | **Pending** |
| **Safety** | `safety/path_validator.py` | Canonical path sandboxing inside `project_root`, symlink/traversal blocking | **Pending** |
| **Safety** | `safety/confirmation.py` | `ConfirmationRequest` generation & explicit `ConfirmationDecision` gate | **Pending** |
| **Safety** | `safety/backup_manager.py` | Timestamped pre-write snapshots in `.deskpilot_backups/` | **Pending** |
| **Operations** | `operations/*.py` | Deterministic tools for Word, Excel, PDF, Images, and File Management | **Pending** |
| **UI** | `ui/main_window.py` | Minimal Phase 2 diagnostic window (full interactive panels pending) | **Minimal Shell** |

*Table 4.1 Modules of the proposed system, their functions, and implementation status.*

### 4.3 Configuration, Schema & Audit Data Design

Unlike multi-user web platforms, DeskPilot uses local immutable configuration, Pydantic contracts, and append-only log files:

| Artifact / Structure | Key Fields | Purpose & Owner |
| :--- | :--- | :--- |
| **`AppConfig`** (`config.py`) | `base_dir`, `workspace_dir`, `logs_dir`, `ollama_base_url`, `ollama_model`, `ollama_timeout_seconds`, `ollama_temperature`, `ollama_format_mode`, `max_scanned_files` (500), `max_prompt_metadata_files` (50) | Immutable runtime settings with env overrides; validated at startup |
| **`FileMetadata`** (`core/intent_parser.py`) | `relative_path`, `extension`, `size_bytes`, `modified_at` | Bounded workspace metadata sent to LLM (raw file contents never sent) |
| **`IntentEnvelope`** (`core/intent_parser.py`) | `intent`, `operation_type` (`read`/`write`), `files`, `parameters`, `requires_confirmation`, `clarification_needed`, `clarification_question` | Strict 7-key JSON contract (`extra="forbid"`) between LLM and validator |
| **`OperationSpec`** (`core/operation_registry.py`) | `name`, `category` (`word`/`excel`/`pdf`/`image`/`file`), `operation_type`, `description`, `parameter_hints` | Authoritative allowlist metadata; overrides LLM `read`/`write` claims |
| **Logs & History** (`logs/`) | `logs/deskpilot.log` (text), `logs/history.jsonl` (planned JSONL audit records) | Rotating operational logs and persistent execution history |

*Table 4.2 Configuration, schema contracts, and audit data structures.*

### 4.4 System Workflow

```mermaid
flowchart TD
    A["User selects workspace & enters instruction"] --> B["FileScanner collects bounded FileMetadata (<= 50 items)"]
    B --> C["IntentParser builds system + user prompt with 30 allowlisted ops"]
    C --> D["OllamaClient.chat_structured() -> POST localhost:11434/api/chat"]
    D --> E["extract_json_object() parses JSON (no eval)"]
    E --> F{"Valid IntentEnvelope & safe paths/params?"}
    F -- "No" --> G["Raise IntentParseError -> show error in UI"]
    F -- "Yes" --> H{"clarification_needed == true?"}
    H -- "Yes" --> I["Display clarification_question to user"]
    H -- "No" --> J["Lookup OperationSpec in OPERATION_REGISTRY"]
    J --> K{"Registry operation_type == 'write'?"}
    K -- "No (read)" --> L["Execute deterministic tool -> return ExecutionResult"]
    K -- "Yes (write)" --> M["ConfirmationPanel: show files, output path & save options"]
    M --> N{"User approves?"}
    N -- "No (cancel)" --> O["Abort without touching disk"]
    N -- "Yes" --> P["BackupManager snapshots targets -> OutputManager resolves path -> Execute tool"]
    P --> L
    L --> Q["Record in logs/ & update UI"]
```
*Fig. 4.1 End-to-end DeskPilot execution workflow and safety gates.*

### 4.5 Intent Parsing, Allowlist & Fallback Mechanism

To ensure compatibility across different local Ollama versions and quantized models, `OllamaClient.chat_structured()` implements an adaptive structured-output fallback with per-model capability caching (`_capability_cache`). Additionally, `validate_intent_payload()` enforces registry-authoritative `operation_type` and `requires_confirmation` values so a model can never downgrade a `write` operation to `read`.

| Step | Pseudo Code of Adaptive Structured-Output & Validation Pipeline |
| :--- | :--- |
| 1 | `candidates ← _candidate_format_modes(model, response_schema, json_mode)` *(e.g. `["schema", "json", "none"]` or cached mode)* |
| 2 | **for** `mode` **in** `candidates` **do** |
| 3 | &nbsp;&nbsp;&nbsp;&nbsp;send `POST /api/chat` with `temperature` and `format` (`schema`, `"json"`, or omitted) |
| 4 | &nbsp;&nbsp;&nbsp;&nbsp;**if** HTTP 404 or `"model ... not found"` **then raise** `OllamaModelNotFoundError` *(no fallback)* |
| 5 | &nbsp;&nbsp;&nbsp;&nbsp;**if** HTTP status < 400 **then** cache `mode` for `model`; **break** with `raw_response` |
| 6 | &nbsp;&nbsp;&nbsp;&nbsp;**if** HTTP 400 or 422 **then** log warning and try next fallback mode |
| 7 | `payload ← extract_json_object(raw_response)` *(strip markdown fences, scan balanced `{...}`, `json.loads` only)* |
| 8 | `envelope ← IntentEnvelope.model_validate(payload)` *(`extra="forbid"` rejects unexpected keys like `python_code`)* |
| 9 | verify all `envelope.files` have no `..`, absolute paths, null bytes, or shell metacharacters (`; \| & \` $`) |
| 10 | recursively scan `envelope.parameters` for `FORBIDDEN_PARAM_KEYS` (`code`, `command`, `eval`, `exec`, `script`, etc.) and execution regexes |
| 11 | **if** `envelope.clarification_needed` **then** require non-empty `clarification_question` and return with `requires_confirmation = False` |
| 12 | `spec ← get_operation_spec(envelope.intent)` *(reject unknown ops with `DisallowedOperationError`)* |
| 13 | enforce `operation_type ← spec.operation_type` and `requires_confirmation ← (spec.operation_type == "write")` |

*Table 4.3 Pseudo code of the adaptive structured-output and validation pipeline (`core/llm_client.py` and `core/intent_parser.py`).*

### 4.6 Safety, Sandboxing & Confirmation Policy

DeskPilot enforces five hard safety rules:
1. **No Arbitrary Code Execution:** No `eval()`, `exec()`, dynamic imports, or `subprocess` shell calls.
2. **Loopback-Only AI Traffic:** `validate_local_ollama_url()` rejects non-local hosts and embedded credentials.
3. **Allowlist-Only Dispatch:** Only the 30 operations in `APPROVED_OPERATIONS` (`word`: 6, `excel`: 8, `pdf`: 7, `image`: 4, `file`: 5) are accepted.
4. **Write Confirmation Gate:** Every `write` operation requires explicit user approval before modifying disk state.
5. **Pre-Write Backups & Collision Safety (Planned in `safety/`):** Overwrites trigger timestamped backups in `.deskpilot_backups/` and path canonicalization prevents symlink or `..` escapes.

---

## Chapter 5: Result and Discussion

During the current reporting period (**Phases 1–3**), efforts focused on architectural design, environment and diagnostic tooling, local Ollama integration, and strict intent-parsing validation. Because the `operations/` and `safety/` execution layers belong to the upcoming phase, no end-to-end file-mutation benchmarks are reported here.

### 5.1 Literature Review and Functionalities of the System

The literature review established that combining a compact local SLM for intent parsing with deterministic Python tools avoids both the rigidity of traditional RPA and the privacy/cost drawbacks of cloud agents. From this gap, eight core functionalities (`F1`–`F8`) were fixed:

| Sl. No. | Functionality | Description | Current Status |
| :---: | :--- | :--- | :--- |
| **F1** | Localhost-only Ollama client | Loopback-validated HTTP client (`/api/tags`, `/api/chat`) with timeout & fallback handling | **Implemented** |
| **F2** | Startup environment diagnostics | Stdlib checks for Python version, 8 required packages, Ollama binary, API, and model | **Implemented** |
| **F3** | Rotating UTF-8 logging & audit | File + console logging (`logs/deskpilot.log`) and planned `logs/history.jsonl` | **Logging Done; History Pending** |
| **F4** | Strict JSON intent parsing | Bounded metadata prompt, 30-op allowlist, `IntentEnvelope`, anti-injection guards, clarification | **Implemented (Mock-Tested)** |
| **F5** | Workspace scanning & path sandboxing | Bounded directory indexer and canonical `project_root` path validation | **Pending (`FileScanner`, `PathValidator`)** |
| **F6** | Deterministic multi-format tools | 30 Python handlers across `.docx`, `.xlsx`, `.pdf`, images, and file management | **Cataloged; Handlers Pending** |
| **F7** | Write confirmation & backup gate | Interactive confirmation preview, collision-safe naming, `.deskpilot_backups/` snapshots | **Pending (`safety/`)** |
| **F8** | Interactive PySide6 desktop GUI | Workspace picker, file browser, prompt bar, result viewer, confirmation & history panels | **Minimal Diagnostic Shell Only** |

*Table 5.1 Functionalities fixed for DeskPilot and their current status.*

### 5.2 System Design & Implemented Components (Phases 1–3)

The codebase has reached version **`0.3.0-phase3`** with the following implemented deliverables:

| Deliverable | File(s) | Key Verification / Capabilities |
| :--- | :--- | :--- |
| **Architecture & Phase Docs** | `docs/technical_architecture.md`, `docs/phase2_documentation.md`, `docs/phase3_documentation.md` | 6-layer architecture, 11-step workflow, Phase 2 & Phase 3 specifications documented |
| **Configuration & URL Guard** | `config.py` | Rejects non-loopback URLs and embedded credentials; validates temperature `[0.0, 2.0]` and format modes |
| **Startup CLI & Diagnostics** | `main.py`, `core/diagnostics.py`, `core/logger.py` | Verified live via `python main.py --check` (runs cleanly using stdlib only, reporting missing packages/offline Ollama) |
| **Minimal PySide6 Shell** | `ui/main_window.py` | Displays workspace/Ollama/log metadata and live diagnostic status with re-run button |
| **Local LLM Client** | `core/llm_client.py` | Supports `schema` → `json` → `none` capability fallback + caching, typed connection/timeout/model errors |
| **Allowlist & Intent Parser** | `core/operation_registry.py`, `core/intent_parser.py` | 30 operations cataloged; rejects unknown intents, extra JSON keys, unsafe paths, and code-injection payloads |
| **Automated Unit Tests** | `tests/test_setup.py`, `tests/test_llm_integration.py` | 48 mocked unit tests (16 setup + 32 LLM/parser) documented as passing in `.venv` during Phase 3 (`0.14s`) |

*Table 5.2 Implemented modules and verification summary.*

### 5.3 Overall Status of the Work

| Component | Status | Remarks |
| :--- | :--- | :--- |
| Literature review & research gap | **Completed** | Chapter 2 & `Synopsis_Cloud9_updated.docx` |
| 6-layer system architecture & workflow | **Finalised** | `docs/technical_architecture.md` |
| Central config, logging & startup diagnostics | **Completed** | `config.py`, `core/logger.py`, `core/diagnostics.py`, `main.py` |
| Local Ollama HTTP client & format fallback | **Completed** | `core/llm_client.py` |
| 30-operation allowlist & strict intent parser | **Completed** | `core/operation_registry.py`, `core/intent_parser.py` |
| Phase 2 & Phase 3 unit test suites (mocked) | **Completed** | `tests/test_setup.py`, `tests/test_llm_integration.py` |
| Minimal diagnostic PySide6 window | **Completed** | `ui/main_window.py` (Phase 2 shell) |
| Safety layer (`PathValidator`, `ConfirmationManager`, `BackupManager`) | **Pending** | Placeholder `safety/__init__.py` only |
| Deterministic tool handlers (`operations/*.py`) | **Pending** | Placeholder `operations/__init__.py` only |
| Core orchestration (`FileScanner`, `Validator`, `OutputManager`, `ExecutionManager`) | **Pending** | Required to connect parser, safety, and tools |
| Full interactive PySide6 GUI panels | **Pending** | File browser, prompt bar, confirmation & history panels |
| Live Ollama integration & accuracy benchmarking | **Pending** | Dependent on local Ollama + `qwen2.5:3b` + wired tools |

*Table 5.3 Overall status of DeskPilot project components (Completed vs. Pending).*

### 5.4 Discussion & Observations

Four key engineering decisions shape the current implementation:
1. **Stdlib-Only Bootstrap (`config.py`, `core/diagnostics.py`):** Keeping configuration and diagnostics free of third-party imports ensures `python main.py --check` diagnoses missing dependencies or offline Ollama cleanly instead of crashing on `ImportError`.
2. **Registry-Authoritative Write Classification:** `validate_intent_payload()` overrides `operation_type` and `requires_confirmation` using `OPERATION_REGISTRY` so an LLM cannot bypass confirmation by labeling a `write` operation as `read`.
3. **Adaptive Structured Output:** Because different local models and Ollama versions vary in JSON-schema support, `OllamaClient.chat_structured()` degrades gracefully (`schema` → `json` → `none`) and caches the working mode per model.
4. **Current Gaps Identified During Review:**
   * Parameter-level path fields (such as `output_filename`, `output_dir`, `subpath`) are scanned for code injection in `intent_parser.py` but will require canonical path-sandboxing in `core/validator.py` and `safety/path_validator.py`.
   * `README.md` and `ui/main_window.py` still contain Phase 2 labels that should be updated alongside the next phase.
   * Running `python main.py --check` in the bare system Python (`3.13.7`) confirmed the diagnostic runner works, while noting that `.venv` dependencies (`PySide6`, `pydantic`, `pytest`, etc.) and local Ollama (`qwen2.5:3b`) must be installed in the target runtime environment.

### 5.5 Progress Against the Work Schedule

| Phase / Stage | Planned Work | Completed? | Remarks |
| :--- | :--- | :---: | :--- |
| **Phase 1** | Literature review, requirements analysis & 6-layer architecture design | **Yes** | Approved in `docs/technical_architecture.md` |
| **Phase 2** | Python environment setup, `config.py`, UTF-8 logging, diagnostics & minimal GUI shell | **Yes** | Documented in `docs/phase2_documentation.md`; 16 setup tests |
| **Phase 3** | Local Ollama HTTP client, 30-operation allowlist, strict `IntentParser` & security tests | **Yes** | Documented in `docs/phase3_documentation.md`; 32 LLM/parser tests |
| **Phase 4+** | `safety/` sandboxing & backups, `operations/` deterministic tools, `ExecutionManager`, full UI & live evaluation | **No (Next)** | Detailed in Chapter 6 |

*Table 5.4 Phase-wise task allocation and completion status.*

---

## Chapter 6: Future Work Plan

The next phase of DeskPilot will implement the remaining execution, safety, and UI layers, wire them to the existing `IntentParser`, and evaluate the complete system offline against a live local Ollama instance (`qwen2.5:3b`).

| Sl. No. | Work Description | Estimated Duration (Days) |
| :---: | :--- | :---: |
| 1 | Implement `safety/` modules: `path_validator.py` (canonical sandboxing & symlink checks), `confirmation.py`, and `backup_manager.py` (`.deskpilot_backups/`) | 8 |
| 2 | Implement `core/file_scanner.py`, `core/validator.py` (per-operation Pydantic parameter schemas + path checks), and `core/output_manager.py` | 8 |
| 3 | Implement deterministic `operations/` modules: `word_tools.py`, `excel_tools.py`, `pdf_tools.py`, `image_tools.py`, and `file_tools.py` (30 operations) | 18 |
| 4 | Implement `core/execution_manager.py` (11-step background orchestration + JSONL history logging) and wire all handlers into `OPERATION_REGISTRY` | 8 |
| 5 | Build full PySide6 UI panels: workspace picker, `file_browser.py`, prompt input, `confirmation_panel.py`, result viewer, and `history_panel.py` | 12 |
| 6 | End-to-end integration testing & live offline evaluation with Ollama (`qwen2.5:3b`) across representative Word, Excel, PDF, image, and file tasks | 10 |
| 7 | Documentation cleanup (sync `README.md`, user guide) and final project report preparation | 6 |

*Table 6.1 Future work plan for remaining DeskPilot phases (total: 70 days).*

---

## Chapter 7: Conclusion

DeskPilot addresses the privacy and efficiency limitations of cloud-based automation by pairing a small, locally served language model—used strictly for structured intent parsing—with deterministic Python file-processing tools. During Phases 1 to 3, the 6-layer architecture was finalized and the foundational core was built and unit-tested: central localhost-only configuration, rotating UTF-8 logging, stdlib startup diagnostics, a minimal PySide6 diagnostic window, an adaptive Ollama HTTP client, a 30-operation allowlist catalog, and a strict JSON intent parser with anti-injection and registry-enforced confirmation rules.

The remaining work—implementing the `safety/` sandboxing and backup modules, the 30 deterministic handlers in `operations/`, the `ExecutionManager` orchestration pipeline, the full interactive PySide6 interface, and live offline accuracy and latency evaluation—is clearly scoped in Chapter 6 and builds directly on the validated Phase 3 foundation.

---

## References

[1] C. Zhang, H. Huang, C. Ni, J. Mu, S. Qin, S. He, L. Wang, F. Yang, P. Zhao, B. Qiao, C. Du, L. Li, Y. Kang, Z. Jiang, S. Zheng, R. Wang, J. Qian, M. Ma, J.-G. Lou, Q. Lin, S. Rajmohan, and D. Zhang, “UFO2: The Desktop AgentOS,” *arXiv preprint arXiv:2504.14603*, 2025.

[2] P. Průcha, M. Matoušková, and J. Strnad, “Are LLM Agents the New RPA? A Comparative Study with RPA Across Enterprise Workflows,” *arXiv preprint arXiv:2509.04198*, 2025.

[3] W. Wang, D. Han, D. Madrigal Diaz, J. Xu, V. Rühle, and S. Rajmohan, “OdysseyBench: Evaluating LLM Agents on Long-Horizon Complex Office Application Workflows,” *arXiv preprint arXiv:2508.09124*, 2025.

[4] C. Zhang, S. He, L. Li, S. Qin, Y. Kang, Q. Lin, S. Rajmohan, and D. Zhang, “API Agents vs. GUI Agents: Divergence and Convergence,” *arXiv preprint arXiv:2503.11069*, 2025.

[5] P. Belcak, G. Heinrich, S. Diao, Y. Fu, X. Dong, S. Muralidharan, Y. C. Lin, and P. Molchanov, “Small Language Models are the Future of Agentic AI,” *arXiv preprint arXiv:2506.02153*, 2025.

[6] Z. Lu, X. Li, D. Cai, R. Yi, F. Liu, W. Liu, J. Luan, X. Zhang, N. D. Lane, and M. Xu, “Demystifying Small Language Models for Edge Deployment,” in *Proc. Association for Computational Linguistics (ACL)*, 2025.

[7] A. Gupta, B. Thomas, H. Asnani, P. R. Madduru, S. Feroze, S. Subramanian, V. Elango, and M. Gungor, “Small Language Models (SLMs) Can Still Pack a Punch: A Survey (updated 2026),” *arXiv preprint arXiv:2501.05465*, 2025.

[8] M. A. Haque, F. Rahman, K. D. Gupta, K. Shujaee, and R. George, “TinyLLM: Evaluation and Optimization of Small Language Models for Agentic Tasks on Edge Devices,” *arXiv preprint arXiv:2511.22138*, 2025.

[9] D. Paprunia, V. Kharidia, and P. Doshi, “Advancing SLM Tool-Use Capability using Reinforcement Learning,” *arXiv preprint arXiv:2509.04518*, 2025.

[10] Y. Sowti Khiabani, F. Atif, C. Hsu, S. Stahlmann, T. Michels, S. Kramer, B. Heidrich, M. S. Sarfraz, J. Merten, and F. Tafazzoli, “Optimizing Small Language Models for In-Vehicle Function-Calling,” *arXiv preprint arXiv:2501.02342*, 2025.

[11] W. Oliveira, “Less Is More: Engineering Challenges of On-Device Small Language Model Integration in a Mobile Application,” *arXiv preprint arXiv:2604.24636*, 2026.

[12] H. Jafarzadeh Asl, Y. Yu, and V. Partovi Nia, “From Fixed Keys to Readable Schemas: Small Language Models for Vehicle Agent Function Calls,” *arXiv preprint arXiv:2609.09476*, 2026.

[13] E. J. Husom, A. Goknil, M. Astekin, L. K. Shar, A. Kåsen, S. Sen, B. A. Mithassel, and A. Soylu, “Sustainable LLM Inference for Edge AI: Evaluating Quantized LLMs for Energy Efficiency, Output Accuracy, and Inference Latency,” *arXiv preprint arXiv:2504.03360*, 2025.

[14] P. Prieto and P. Abad, “Edge Deployment of Small Language Models: A Comprehensive Comparison of CPU, GPU and NPU Backends,” *arXiv preprint arXiv:2511.22334*, 2025.

[15] Ollama, “Ollama Documentation,” Ollama. [Online]. Available: https://ollama.com/ (accessed 2026).
