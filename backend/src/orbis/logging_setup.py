"""Structured logging: ``key=value`` lines including any ``extra={...}`` fields."""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

_STANDARD_ATTRS = set(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "taskName",
    "color_message",  # uvicorn duplicate of the message with ANSI colours
}


class KeyValueFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = (
            f"{self.formatTime(record, '%Y-%m-%dT%H:%M:%S')} {record.levelname:<7} "
            f"{record.name}: {record.getMessage()}"
        )
        extras = {k: v for k, v in vars(record).items() if k not in _STANDARD_ATTRS}
        if extras:
            base += " " + " ".join(f"{k}={v!r}" for k, v in extras.items())
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def setup_logging(level: str = "INFO", log_file: Path | None = None) -> None:
    """Log to stderr (when there is a console) and, if given, to a rotating file."""
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:  # None when started without a console window
        handlers.append(logging.StreamHandler(sys.stderr))
    if log_file is not None:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(
                logging.handlers.RotatingFileHandler(
                    log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
                )
            )
        except OSError as exc:
            if sys.stderr is not None:
                print(f"warning: cannot write log file {log_file}: {exc}", file=sys.stderr)
    for h in handlers:
        h.setFormatter(KeyValueFormatter())
    root = logging.getLogger()
    for old in root.handlers:
        old.close()
    root.handlers[:] = handlers
    root.setLevel(level.upper())
