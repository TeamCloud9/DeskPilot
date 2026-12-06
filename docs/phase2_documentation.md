# DeskPilot — Phase 2 Documentation

> **Phase:** 2 — Environment Setup, Configuration, Logging, Local Ollama Client, Startup Diagnostics & Minimal Application Shell  
> **Target Environment:** Windows 10 (Python 3.11 / 3.12, cross-platform compatible with macOS/Linux)  
> **Previous Commit:** `0077d39` on `origin/main`

---

## 1. Phase 2 Objectives & Scope

Phase 2 establishes the foundational runtime environment and minimal runnable application shell for DeskPilot without implementing any file manipulation operations yet:

1. **Approved Project Structure:** Create the package hierarchy (`core/`, `operations/`, `safety/`, `ui/`, `tests/`, `workspace/`, `logs/`) aligned with [technical_architecture.md](technical_architecture.md).
2. **Dependency Management:** Define `requirements.txt` for the approved Python stack (`PySide6`, `pydantic`, `httpx`, `python-docx`, `openpyxl`, `pypdf`, `Pillow`, `pytest`).
3. **Configuration (`config.py`):** Centralize paths, timeouts, logging settings, and Ollama settings with strict `localhost` / loopback enforcement, configurable model names, and zero hardcoded credentials or external cloud endpoints.
4. **Logging (`core/logger.py`):** Configure rotating UTF-8 file logging (`logs/deskpilot.log`) and console logging.
5. **Local Ollama Client (`core/llm_client.py`):** Implement a local-only HTTP client against Ollama's REST API (`/api/tags` and `/api/chat`).
6. **Startup Diagnostics (`core/diagnostics.py`):** Detect and report missing Python packages, missing Ollama installation, offline Ollama server, and unavailable models with clear remediation commands.
7. **Minimal Runnable Application (`main.py` & `ui/main_window.py`):** Provide CLI (`--check`, `--cli`, `--strict`, `--model`) and minimal PySide6 GUI startup modes.
8. **Windows 10 Installation Guide (`README.md`):** Document exact PowerShell and CMD commands for setting up Python, `.venv`, dependencies, and Ollama on Windows 10.
9. **Verification (`tests/test_setup.py`):** Validate configuration, security boundaries, logging, diagnostics, and minimal startup through automated tests.

---

## 2. Files Created & Updated

| File | Purpose |
| :--- | :--- |
| `.gitignore` | Ignores `.venv/`, `__pycache__/`, `.pytest_cache/`, `.deskpilot_backups/`, runtime files inside `logs/` and `workspace/` (preserving `.gitkeep`), and OS/IDE clutter. |
| `requirements.txt` | Pins safe major-version ranges for `PySide6`, `pydantic`, `httpx`, `python-docx`, `openpyxl`, `pypdf`, `Pillow`, and `pytest`. |
| `config.py` | Immutable `AppConfig` dataclass, environment variable overrides, and `validate_local_ollama_url()` loopback enforcement. |
| `main.py` | Entry point orchestrating configuration loading, logging setup, local `OllamaClient` validation, startup diagnostics, CLI mode, and minimal GUI launch. |
| `README.md` | Step-by-step Windows 10 installation and usage instructions with exact PowerShell/CMD terminal commands. |
| `core/__init__.py` | Package initializer for `core`. |
| `core/logger.py` | `setup_logging()` and `get_logger()` configuring UTF-8 rotating file and stream handlers. |
| `core/llm_client.py` | `OllamaClient`, typed error hierarchy, `matches_model_name()`, health checks, and `/api/chat` wrapper. |
| `core/diagnostics.py` | Stdlib-only startup diagnostic suite checking Python version, PyPI dependencies, Ollama executable, local server status, and model availability. |
| `ui/__init__.py` | Package initializer for `ui`. |
| `ui/main_window.py` | Minimal Phase 2 `MainWindow` displaying workspace path, local Ollama config, and interactive diagnostic output. |
| `operations/__init__.py` | Placeholder package for deterministic file tools (intentionally unimplemented in Phase 2). |
| `safety/__init__.py` | Placeholder package for path validation, confirmation, and backups (implemented in later phases). |
| `tests/__init__.py` | Package initializer for `tests`. |
| `tests/test_setup.py` | 16 automated `pytest` tests verifying Phase 2 modules and startup behavior. |
| `logs/.gitkeep` | Tracks the `logs/` directory in Git while ignoring generated `.log` files. |
| `workspace/.gitkeep` | Tracks the `workspace/` directory in Git while ignoring user files. |

---

## 3. Detailed Implementation Walkthrough

### 3.1 Configuration & Localhost Security (`config.py`)
- **Stdlib-Only Design:** `config.py` imports only Python standard library modules (`dataclasses`, `os`, `pathlib`, `urllib.parse`). This guarantees configuration and diagnostics can load cleanly even on a fresh Windows 10 Python installation before `pip install -r requirements.txt` is run.
- **Loopback Enforcement (`validate_local_ollama_url`):**
  - Allows only `http` or `https` schemes.
  - Restricts `hostname` strictly to `ALLOWED_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}`. Any external or LAN host (e.g., `https://api.openai.com/v1`, `http://192.168.1.50:11434`) raises `ValueError`.
  - Rejects URLs containing embedded username/password credentials.
- **Configurable Settings (`AppConfig`):**
  - `ollama_base_url`: defaults to `http://localhost:11434`, overridable via `DESKPILOT_OLLAMA_URL`.
  - `ollama_model`: defaults to `qwen2.5:3b`, overridable via `DESKPILOT_OLLAMA_MODEL`.
  - `ollama_timeout_seconds`: defaults to `30.0`, overridable via `DESKPILOT_OLLAMA_TIMEOUT` (validated as `> 0`).
  - `log_level`: defaults to `INFO`, overridable via `DESKPILOT_LOG_LEVEL`.
  - Directory paths (`workspace_dir`, `logs_dir`, `log_file`, `history_file`) are resolved dynamically from `base_dir` using `pathlib.Path` for Windows 10 and POSIX compatibility.
  - Constants defined for later phases: `REQUIRED_PACKAGES`, `DEFAULT_SUPPORTED_EXTENSIONS`, `PROTECTED_DIR_NAMES`, `backup_dir_name = ".deskpilot_backups"`, and `max_scanned_files = 500`.

### 3.2 UTF-8 Rotating Logging (`core/logger.py`)
- `setup_logging(config, console=True)` ensures `logs/` exists and configures the `deskpilot` logger.
- Uses `logging.handlers.RotatingFileHandler` writing to `logs/deskpilot.log` with explicit `encoding="utf-8"` (preventing Windows 10 `cp1252` encoding errors), `maxBytes=5 MB`, and `backupCount=3`.
- Clears pre-existing handlers on re-initialization so repeated calls (such as in automated tests) never duplicate log lines.
- `get_logger(name)` provides namespaced child loggers under `deskpilot.*`.

### 3.3 Local Ollama API Client (`core/llm_client.py`)
- `OllamaClient(config)` validates `config.ollama_base_url` via `validate_local_ollama_url()` and stores `model` and `timeout_seconds` without any API keys or auth headers.
- Imports `httpx` lazily via `_import_httpx()`, raising a clear `OllamaClientError` if `httpx` is missing rather than failing at module import time.
- **Methods implemented:**
  - `list_models()`: Calls `GET {base_url}/api/tags` and extracts installed model names, translating connection/timeout errors into `OllamaConnectionError`.
  - `check_health()`: Returns `(healthy: bool, models: list[str], message: str)`.
  - `is_model_available(model_name=None)`: Uses `matches_model_name()` (supporting exact tags and `:latest` normalization) to confirm whether the configured model is pulled locally, returning exact `ollama pull <model>` remediation when absent.
  - `chat(messages, json_mode=True, model=None)`: Sends `POST {base_url}/api/chat` with `stream=False` and `format="json"` (when `json_mode=True`), raising `OllamaModelNotFoundError` on HTTP 404.

### 3.4 Startup Diagnostics (`core/diagnostics.py`)
- Built entirely on the Python standard library (`importlib.util`, `shutil`, `urllib.request`, `json`, `sys`, `os`, `pathlib`) so diagnostics always run even when third-party dependencies are missing.
- **`run_startup_diagnostics(config)` executes five checks:**
  1. `check_python_version()`: Fails if `< 3.11`, warns if `>= 3.14` (recommending Python `3.11` or `3.12` for prebuilt `PySide6` wheels on Windows 10), passes for `3.11–3.13`.
  2. `check_python_packages()`: Inspects `REQUIRED_PACKAGES` via `importlib.util.find_spec()`. Reports exact missing package names and fix command `pip install -r requirements.txt`.
  3. `check_ollama_installation()`: Checks `shutil.which("ollama")`, `%LOCALAPPDATA%\Programs\Ollama\ollama.exe` (Windows 10 default installer path), and `/Applications/Ollama.app` (macOS). Reports `winget install Ollama.Ollama` / download URL if missing.
  4. `check_ollama_server_and_model()` — **Server check:** Queries `{ollama_base_url}/api/tags` with `urllib.request`. If unreachable, prompts the user to launch the Ollama app or run `ollama serve`.
  5. `check_ollama_server_and_model()` — **Model check:** Verifies `config.ollama_model` via `matches_model_name()`. If missing, lists currently installed models and gives `ollama pull <model>`.
- Returns an immutable `DiagnosticReport` with `format_report()`, `is_ready`, and `has_failures`.

### 3.5 Minimal Application Entry Point & GUI (`main.py`, `ui/main_window.py`)
- **`main.py`:**
  - Supports `--check` (run diagnostics and exit `0`/`1`), `--cli` (terminal startup without GUI), `--strict` (exit non-zero if any check fails), and `--model <tag>` (override model at launch).
  - Initializes `AppConfig`, configures file logging, constructs `OllamaClient(config)` to enforce localhost validation, logs and prints `DiagnosticReport`, and either exits cleanly in CLI/check mode or launches `ui.main_window.launch_gui()`.
  - If `PySide6` is missing during default GUI launch, prints a clear diagnostic error and `--cli` fallback hint instead of crashing with an unhandled `ImportError`.
- **`ui/main_window.py`:**
  - Minimal `MainWindow(QMainWindow)` showing the application header, workspace path, local Ollama URL/model, log file location, formatted diagnostic output (`QTextEdit`), and **Re-run Diagnostics** / **Close** buttons.
  - No file operations are exposed or implemented yet.

### 3.6 Windows 10 Installation Documentation (`README.md`)
Documented complete Windows 10 setup steps with copy-pasteable commands:
- Installing Python 3.12 (`winget install Python.Python.3.12`) and Ollama (`winget install Ollama.Ollama`).
- Creating and activating `.venv` in PowerShell (`py -3.12 -m venv .venv`, `.\.venv\Scripts\Activate.ps1`, plus `Set-ExecutionPolicy` guidance) and CMD (`.\.venv\Scripts\activate.bat`).
- Installing dependencies (`python -m pip install --upgrade pip`, `pip install -r requirements.txt`).
- Starting Ollama (`ollama serve`), pulling `qwen2.5:3b` (`ollama pull qwen2.5:3b`), setting optional PowerShell environment variables, running `python main.py --check` / `python main.py` / `python main.py --cli`, and running `pytest -v`.

---

## 4. Verification & Test Results

### 4.1 Virtual Environment & Dependency Installation
- Created `.venv` locally and installed all packages from `requirements.txt`:
  - `PySide6==6.12.1`, `pydantic==2.14.4`, `httpx==0.29.0`, `python-docx==1.2.0`, `openpyxl==3.1.5`, `pypdf==5.9.0`, `Pillow==11.3.0`, `pytest==8.4.2`.

### 4.2 Automated Test Suite (`.venv/bin/pytest -v`)
All **16 tests** in `tests/test_setup.py` passed in **0.04s**:
- Loopback URL allowlist (`localhost`, `127.0.0.1`, `[::1]`) and rejection of external/invalid URLs and embedded credentials (6 parameterized cases).
- Environment variable configuration overrides (`DESKPILOT_OLLAMA_URL`, `DESKPILOT_OLLAMA_MODEL`, `DESKPILOT_OLLAMA_TIMEOUT`).
- UTF-8 log creation and duplicate-handler prevention in `setup_logging()`.
- Model name matching with and without `:latest`.
- `OllamaClient` rejection of non-local URLs and mocked `/api/tags` health check via `httpx`.
- Diagnostic detection for missing Python packages, missing Ollama executable, offline Ollama server, and missing model.
- `main.py --cli` startup/log creation and `main.py --check` non-zero exit code on failure.

### 4.3 Runtime Smoke Checks
- **Pre-install & Post-install CLI Check (`.venv/bin/python main.py --cli`):**
  - Successfully initialized configuration, wrote startup diagnostics to `logs/deskpilot.log`, reported `[PASS] Python Packages: All 8 required Python packages are installed.`, `[WARN]` for Python `3.14.4` vs. recommended `3.11`/`3.12`, and `[FAIL]` for Ollama installation/server/model (as Ollama is not installed on this test machine).
- **Minimal PySide6 GUI Check (`QT_QPA_PLATFORM=offscreen`):**
  - Instantiated `MainWindow(cfg, rep)` cleanly and verified window title `DeskPilot (0.2.0-phase2)`.

---

## 5. Summary

Phase 2 successfully put DeskPilot's complete project skeleton, environment, and safety-first configuration in place:
- **Structure & Setup:** All approved directories, `.gitignore`, `requirements.txt`, and Windows 10 setup instructions (`README.md`) are committed and tracked.
- **Local-Only & Credential-Free:** `config.py` and `core/llm_client.py` strictly enforce loopback Ollama endpoints (`localhost`/`127.0.0.1`/`::1`) with configurable model tags and zero cloud calls or hardcoded keys.
- **Fail-Clear Diagnostics & Logging:** `core/diagnostics.py` and `core/logger.py` work even without third-party dependencies installed, clearly pinpointing missing packages, missing Ollama binaries, offline servers, or unpulled models while recording UTF-8 logs in `logs/deskpilot.log`.
- **Verified Minimal App:** Both the CLI diagnostic mode (`main.py --cli`) and minimal PySide6 shell (`ui/main_window.py`) run cleanly, and all **16/16** Phase 2 unit tests pass (`pytest -v`) with file operations intentionally deferred to subsequent phases.
