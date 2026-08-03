"""Logging setup and secret redaction."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Sequence
import sys


def redact_url(url: str) -> str:
    if "api_key=" not in url:
        return url
    prefix, remainder = url.split("api_key=", 1)
    return prefix + "api_key=REDACTED" + ("&" + remainder.split("&", 1)[1] if "&" in remainder else "")


def redact_command(command: Sequence[str]) -> list[str]:
    sanitized: list[str] = []
    hide_next = False
    for argument in command:
        if hide_next:
            sanitized.append("REDACTED")
            hide_next = False
        elif argument == "--api-key":
            sanitized.append(argument)
            hide_next = True
        elif argument.startswith("--api-key="):
            sanitized.append("--api-key=REDACTED")
        else:
            sanitized.append(argument)
    return sanitized


def configure_logging(log_path: Path | None, level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    formatter = logging.Formatter("%(asctime)s\t%(levelname)s\t%(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    root.addHandler(stream)
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
