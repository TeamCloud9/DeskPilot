# DeskPilot

DeskPilot is a privacy-preserving, locally deployed AI desktop assistant for automating routine file operations across Word (`.docx`), Excel (`.xlsx`), PDF (`.pdf`), images, and local directories.

> **Core Design Principle:** The local LLM interprets plain-language intent into structured JSON; deterministic Python functions perform all actual file operations.

---

## Project Status

- **Phase 1:** Technical architecture approved (`docs/technical_architecture.md`)
- **Phase 2 (Current):** Windows 10 Python environment setup, project directory structure, configuration, UTF-8 logging, localhost-only Ollama client, startup diagnostics, and minimal application shell.

---

## Directory Structure

```text
DeskPilot/
├── main.py                  # Application entry point & startup diagnostics runner
├── config.py                # Central localhost-only config & env overrides
├── requirements.txt         # Python dependencies
├── README.md                # Windows 10 setup & usage instructions
├── docs/
│   └── technical_architecture.md
├── core/
│   ├── __init__.py
│   ├── diagnostics.py       # Python, package, Ollama binary, server & model checks
│   ├── llm_client.py        # Local loopback Ollama HTTP API client
│   └── logger.py            # Rotating UTF-8 file & console logging
├── operations/              # Deterministic file tools (added in upcoming phases)
├── safety/                  # Path sandboxing, confirmation & backups (upcoming phases)
├── ui/
│   ├── __init__.py
│   └── main_window.py       # Minimal Phase 2 PySide6 diagnostic window
├── tests/
│   ├── __init__.py
│   └── test_setup.py        # Phase 2 setup & diagnostic tests
├── workspace/               # Default local project workspace
└── logs/                    # Rotating logs (logs/deskpilot.log)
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
$env:DESKPILOT_OLLAMA_TIMEOUT = "30"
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
