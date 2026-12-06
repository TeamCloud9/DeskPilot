# DESKPILOT

### Phase 2 — Explained in Easy Terms

---

## What is Phase 2?

Phase 2 prepares the basic software environment so DeskPilot can run properly. It creates the project structure, sets up Python libraries, connects to a local AI model through Ollama, checks for problems, and opens a basic desktop window.

> **Think of it like building a house:** Phase 2 creates the foundation and basic utilities. The actual file-management features are added in later phases.

### What this guide covers
1. The purpose of Phase 2
2. What each folder and file does
3. How configuration, logging and Ollama work
4. How startup checks work
5. How to run and test the application
6. What is complete — and what is still pending

---

## 1. What are we building in Phase 2?

The goal is to prepare the parts DeskPilot needs before it can manage files. This phase focuses on the foundation, not on file operations.

> **Note:** Phase 2 does not yet let DeskPilot rename, move, delete or edit files. Those features are intentionally left for later phases.

---

## 2. Understanding the project folders

Imagine the project as an office. Each folder is a department with a particular responsibility.

| Folder | What it is for |
| :--- | :--- |
| `core/` | The main internal logic of the application. |
| `operations/` | Will contain file actions such as rename, move and delete. |
| `safety/` | Will contain safety checks, confirmations and backup logic. |
| `ui/` | The graphical interface — the windows and buttons users see. |
| `tests/` | Automated checks to verify that the code behaves correctly. |
| `workspace/` | The folder where managed user files will be placed or accessed. |
| `logs/` | Stores records of application activity and errors. |

Example: when a future version renames a file, the interface can receive the user's instruction, core logic can coordinate the request, safety checks can validate it, and the operations module can perform the rename.

---

## 3. Dependencies — `requirements.txt`

Dependencies are external Python libraries that provide ready-made functionality. They are like tools in a toolbox: instead of writing everything from scratch, DeskPilot uses libraries built for specific jobs.

| Library | Simple purpose |
| :--- | :--- |
| `PySide6` | Builds the desktop graphical interface. |
| `Pydantic` | Validates data and checks that it has the expected structure. |
| `HTTPX` | Sends HTTP requests to the local Ollama server. |
| `python-docx` | Reads and edits Word documents. |
| `openpyxl` | Works with Excel spreadsheets. |
| `pypdf` | Reads and processes PDF files. |
| `Pillow` | Works with images. |
| `pytest` | Runs automated tests. |

Install all listed dependencies from the project folder with:

```bash
pip install -r requirements.txt
```

---

## 4. Configuration — `config.py`

The configuration file is the application's central settings manager. It keeps important values in one place so the developer does not have to search through many files to change a setting.

| Setting | Example | Meaning |
| :--- | :--- | :--- |
| Ollama URL | `http://localhost:11434` | Where the local Ollama server is expected to run. |
| Model | `qwen2.5:3b` | Which installed AI model DeskPilot should use by default. |
| Timeout | `30 seconds` | How long to wait for a response before timing out. |
| Log level | `INFO` | How much detail to record in the logs. |

The settings can also be overridden using environment variables. This makes it possible to change settings without editing the source code.

---

## 5. Localhost security — keeping AI requests on this computer

DeskPilot is configured to connect only to a local Ollama server. `'Localhost'` means this same computer. The allowed addresses are `localhost`, `127.0.0.1` and `::1`. External or LAN addresses are rejected, as are URLs containing embedded usernames or passwords.

> **Why this matters:** it enforces the project's local-only connection rule. The application is not configured to send prompts to an external cloud API.

---

## 6. Logging — `core/logger.py`

Logging means keeping a record of what happens inside the application. If something goes wrong, the developer can inspect the log instead of guessing.

The log is stored at `logs/deskpilot.log`. It uses UTF-8 encoding so text is handled reliably on Windows. The file rotates at 5 MB and keeps up to three backup log files.

Example of what a log might look like:

```text
INFO: Application started
INFO: Ollama connection successful
WARNING: Document not found
ERROR: Failed to process document
```

*These are illustrative examples, not quoted test output.*

---

## 7. Ollama Client — `core/llm_client.py`

This file is the communication bridge between DeskPilot and Ollama. Ollama runs the AI model locally, while the client sends it messages and receives its replies.

The client checks which models are installed, checks whether the server is reachable, and sends chat requests to the selected model.

| API endpoint | What it does |
| :--- | :--- |
| `/api/tags` | Returns the list of models installed in Ollama. |
| `/api/chat` | Sends a conversation to the selected model and gets a response. |

If the required model is not installed, the application can show a command such as:

```bash
ollama pull qwen2.5:3b
```

*That command downloads the specified model. It does not install Ollama itself.*

---

## 8. Startup diagnostics — `core/diagnostics.py`

Diagnostics are like a pre-flight check. Before DeskPilot starts, the program checks whether the important parts are available.

| Check | Question it answers |
| :--- | :--- |
| Python version | Is the installed Python version supported or recommended? |
| Python packages | Are all required libraries installed? |
| Ollama installation | Is the Ollama program installed? |
| Ollama server | Is the local Ollama service running and reachable? |
| Model availability | Has the selected model been downloaded into Ollama? |

A diagnostic report may show `PASS`, `WARN` or `FAIL`. If something is missing, it should explain what needs to be fixed and provide a useful command where possible.

---

## 9. Starting DeskPilot — `main.py` and the GUI

`main.py` is the entry point: it loads settings, starts logging, runs diagnostics and decides whether to start the command-line mode or graphical interface.

`ui/main_window.py` creates the basic desktop window. In this phase it displays the workspace location, Ollama settings, log location and diagnostic results. It also has buttons to rerun diagnostics and close the window.

| Command | Meaning |
| :--- | :--- |
| `python main.py --check` | Run diagnostics and exit. |
| `python main.py --cli` | Run in terminal mode without opening the GUI. |
| `python main.py --strict` | Use strict diagnostic failure handling. |
| `python main.py --model qwen2.5:3b` | Override the model for this launch. |
| `python main.py` | Start the default application, including the GUI. |

---

## 10. How everything works together

The startup sequence can be understood as a simple chain:

1. **Launch** — The user runs `main.py`.
2. **Load settings** — DeskPilot reads its configuration.
3. **Start logging** — The application prepares its log file.
4. **Check Ollama** — The application validates and checks the local AI connection.
5. **Run diagnostics** — It checks Python, libraries, Ollama and the selected model.
6. **Open the application** — It continues in CLI mode or opens the basic desktop window.

---

## 11. How was Phase 2 tested?

The project includes automated tests run with `pytest`. The documentation reports that all 16 tests passed in 0.04 seconds.

The tests covered configuration and local URL restrictions, environment-variable overrides, logging behavior, model-name matching, Ollama client behavior, diagnostic checks, and command-line startup behavior.

The GUI was also instantiated in an offscreen test, and its window title was checked.

> **Important qualification:** Ollama was not installed on the test machine. The diagnostics correctly reported that Ollama, its server and the selected model were unavailable. Therefore, the test results do not demonstrate a successful live conversation with a running Ollama model.

---

## 12. What is complete — and what comes later?

| Ready in Phase 2 | Not implemented yet |
| :--- | :--- |
| Project folder structure | Actual file renaming |
| Dependency list and setup guide | Moving and deleting files |
| Central configuration | Editing document contents |
| Logging and startup diagnostics | Full safety and backup workflows |
| Local Ollama client structure | Complete AI-powered file-management workflow |
| Basic desktop window and CLI modes | Finished user-facing file tools |

---

## 13. Key terms to remember

| Term | Easy meaning |
| :--- | :--- |
| `API` | A way for two software programs to communicate. |
| `Localhost` | Your own computer acting as the server. |
| `Dependency` | An external library the project needs. |
| `Logging` | A record of what the application does and what goes wrong. |
| `Diagnostics` | Checks that tell whether the application is ready to run. |
| `GUI` | Graphical user interface — windows, buttons and visual controls. |
| `CLI` | Command-line interface — using the application through a terminal. |

---

## 14. Short explanation for a presentation or viva

> Phase 2 prepares DeskPilot's technical foundation. It creates the project structure, defines the required Python libraries, centralizes application settings, adds logging and startup diagnostics, and creates a local Ollama client that only accepts loopback connections. It also provides a basic command-line and desktop startup interface. The reported 16 automated tests passed. Actual file-management operations are intentionally deferred to later phases.
