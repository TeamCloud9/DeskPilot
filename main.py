"""Application entry point for DeskPilot."""

from __future__ import annotations

import argparse
import importlib.util
import sys

from config import AppConfig, load_config
from core.diagnostics import DiagnosticReport, run_startup_diagnostics
from core.llm_client import OllamaClient
from core.logger import get_logger, setup_logging


def build_arg_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for DeskPilot startup modes."""
    parser = argparse.ArgumentParser(
        prog="deskpilot",
        description="DeskPilot — Local privacy-preserving AI file automation assistant.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run dependency and local Ollama startup diagnostics and exit.",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Start in headless terminal mode without opening the PySide6 GUI.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with a non-zero status code if any diagnostic check fails.",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override the configured local Ollama model tag (e.g. qwen2.5:3b).",
    )
    return parser


def _log_diagnostics(report: DiagnosticReport) -> None:
    """Write every diagnostic item to the DeskPilot log."""
    logger = get_logger("startup")
    for item in report.checks:
        level_fn = logger.warning if item.status in {"WARN", "FAIL"} else logger.info
        level_fn("[%s] %s: %s", item.status, item.name, item.summary)
        if item.remediation:
            logger.info("Remediation (%s): %s", item.name, item.remediation)


def main(argv: list[str] | None = None) -> int:
    """Initialize DeskPilot, run startup diagnostics, and start minimal UI or CLI."""
    args = build_arg_parser().parse_args(argv)

    try:
        config = AppConfig(ollama_model=args.model) if args.model else load_config()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    setup_logging(config, console=False)
    logger = get_logger("main")
    logger.info(
        "Starting %s %s (workspace=%s, ollama=%s, model=%s)",
        config.app_name,
        config.version,
        config.workspace_dir,
        config.ollama_base_url,
        config.ollama_model,
    )

    # Validate local-only Ollama client configuration early (without cloud credentials).
    OllamaClient(config)

    report = run_startup_diagnostics(config)
    _log_diagnostics(report)
    print(report.format_report())

    if args.check:
        return 0 if report.is_ready else 1

    if args.cli:
        if args.strict and report.has_failures:
            return 1
        print(
            f"\n{config.app_name} minimal application initialized "
            f"(logs: {config.log_file})."
        )
        return 0

    if importlib.util.find_spec("PySide6") is None:
        print(
            "\nCannot launch desktop GUI because 'PySide6' is not installed.\n"
            "Run: pip install -r requirements.txt\n"
            "Or run in terminal mode with: python main.py --cli",
            file=sys.stderr,
        )
        return 1

    if args.strict and report.has_failures:
        return 1

    from ui.main_window import launch_gui

    return launch_gui(config=config, report=report)


if __name__ == "__main__":
    raise SystemExit(main())
