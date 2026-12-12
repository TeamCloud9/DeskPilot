# DeskPilot

DeskPilot is a privacy-preserving, locally deployed AI desktop assistant for automating routine file operations across Word (`.docx`), Excel (`.xlsx`), PDF (`.pdf`), images, and local directories.

> **Core Design Principle:** The local LLM interprets plain-language intent into structured JSON; deterministic Python functions perform all actual file operations.

---

## Project Status

- **Phase 1:** Technical architecture approved (`docs/technical_architecture.md`)
- **Phase 2:** Windows Python environment, localhost-only config, UTF-8 logging, and startup diagnostics
- **Phase 3:** Local Ollama HTTP client (`qwen2.5:3b`), metadata-only `FileScanner`, and structured JSON `IntentParser`
- **Phase 4:** Path sandboxing, backup & confirmation gating, allowlist validation, and 30 deterministic file operations across Word, Excel, PDF, images, and local directories
- **Phase 5 (Current):** Full PySide6 desktop GUI (file browser, write confirmation panel, JSONL operation history) and end-to-end verification

---

## Directory Structure

```text
DeskPilot/
├── main.py                  # Application entry point & startup diagnostics runner
├── config.py                # Central localhost-only config & env overrides
├── requirements.txt         # Python dependencies
├── README.md                # Windows setup & usage instructions
├── docs/                    # Architecture & phase documentation
├── core/
│   ├── diagnostics.py       # Python, package, Ollama binary, server & model checks
│   ├── execution_manager.py # Orchestrates scan -> parse -> validate -> confirm -> execute
│   ├── file_scanner.py      # Bounded metadata-only workspace scanner
│   ├── intent_parser.py     # Plain-language -> strict JSON intent parser
│   ├── llm_client.py        # Local loopback Ollama HTTP API client
│   ├── logger.py            # Rotating UTF-8 file & console logging
│   ├── operation_registry.py# Allowlisted catalog of 30 operations
│   ├── output_manager.py    # Collision-safe output naming & backup integration
│   └── validator.py         # Pydantic parameter & path validation
├── operations/              # Deterministic file tools (Word, Excel, PDF, Images, Files)
├── safety/                  # Path sandboxing, confirmation gating & backup manager
├── ui/
│   ├── main_window.py       # Interactive PySide6 desktop window
│   ├── file_browser.py      # Workspace tree viewer
│   ├── confirmation_panel.py# Write-operation approval & overwrite/backup controls
│   └── history_panel.py     # Persistent operation history (logs/history.jsonl)
├── tests/                   # Unit, security, LLM integration & UI test suites
├── workspace/               # Default local project workspace
└── logs/                    # Rotating logs (logs/deskpilot.log) & history.jsonl
```

---

## Windows 10 Installation & Setup

### 1. Prerequisites
- **OS:** Windows 10 (64-bit)
- **Python:** Python **3.11** or **3.12** (recommended for prebuilt `PySide6` wheels)
- **Local LLM Runtime:** [Ollama for Windows](https://ollama.com/download/windows)

Install Python 3.12 and Ollama on Windows 10 (PowerShell):

```powershell
winget install Python.Python.3.12
winget install Ollama.Ollama
```

Verify Python is available:

```powershell
py -3.12 --version
```

### 2. Clone the Repository & Create a Virtual Environment

**PowerShell:**
```powershell
git clone https://github.com/TeamCloud9/DeskPilot.git
cd DeskPilot
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> If PowerShell blocks script activation, allow local scripts for your user once:
> ```powershell
> Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
> ```

**Command Prompt (CMD):**
```bat
git clone https://github.com/TeamCloud9/DeskPilot.git
cd DeskPilot
py -3.12 -m venv .venv
.\.venv\Scripts\activate.bat
```

### 3. Install Python Dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Set Up Local Ollama & Pull a Quantized Model

Start Ollama (if the desktop app isn't already running in the system tray) and pull the default model (`qwen2.5:3b`):

```powershell
ollama serve
```

In a second terminal window, pull and verify the model:

```powershell
ollama pull qwen2.5:3b
ollama list
```

### 5. Optional Configuration (Environment Variables)

DeskPilot connects **only** to a local loopback Ollama URL (`localhost`, `127.0.0.1`, or `::1`) and never uses hardcoded API keys or external cloud services.

**PowerShell:**
```powershell
$env:DESKPILOT_OLLAMA_URL = "http://localhost:11434"
$env:DESKPILOT_OLLAMA_MODEL = "qwen2.5:3b"
$env:DESKPILOT_OLLAMA_TIMEOUT = "300"
$env:DESKPILOT_OLLAMA_FORMAT_MODE = "json"
$env:DESKPILOT_LOG_LEVEL = "INFO"
```

---

## Running DeskPilot & Diagnostics

Run the startup diagnostic check (verifies Python version, required packages, Ollama installation, local API server, and model availability):

```powershell
python main.py --check
```

Start the minimal desktop GUI:

```powershell
python main.py
```

Start in headless terminal mode (no GUI window):

```powershell
python main.py --cli
```

Override the model tag at launch:

```powershell
python main.py --model qwen2.5:3b
```

---

## Running Tests

```powershell
pytest -v
```
