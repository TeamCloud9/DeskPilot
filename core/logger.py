"""Logging configuration for DeskPilot."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys

from config import AppConfig


_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def _resolve_log_level(level_name: str) -> int:
    """Convert a string log level name to a standard logging level."""
    numeric = getattr(logging, level_name.strip().upper(), None)
    return numeric if isinstance(numeric, int) else logging.INFO


def setup_logging(config: AppConfig, *, console: bool = True) -> logging.Logger:
    """Configure the root 'deskpilot' logger with rotating UTF-8 file and console handlers."""
    config.ensure_directories()

    logger = logging.getLogger("deskpilot")
    logger.setLevel(_resolve_log_level(config.log_level))
    logger.propagate = False

    # Clear prior handlers so repeated initialization (e.g. in tests) never duplicates lines.
    for existing in list(logger.handlers):
        logger.removeHandler(existing)
        existing.close()

    formatter = logging.Formatter(fmt=_LOG_FORMAT, datefmt=_DATE_FORMAT)

    log_path = Path(config.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        filename=log_path,
        maxBytes=config.log_max_bytes,
        backupCount=config.log_backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    if console:
        stream_handler = logging.StreamHandler(stream=sys.stdout)
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

    return logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the 'deskpilot' namespace."""
    if name == "deskpilot" or name.startswith("deskpilot."):
        return logging.getLogger(name)
    return logging.getLogger(f"deskpilot.{name}")
