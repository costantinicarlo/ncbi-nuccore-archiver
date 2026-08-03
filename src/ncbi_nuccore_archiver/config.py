"""Configuration helpers."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


DEFAULT_TOOL = "ncbi-nuccore-archiver"


@dataclass(frozen=True)
class NcbiConfig:
    email: str
    tool: str
    api_key: str
    timeout: int
    retries: int
    batch_size: int


def ncbi_config(
    *,
    email: str | None = None,
    tool: str | None = None,
    api_key: str | None = None,
    timeout: int = 60,
    retries: int = 4,
    batch_size: int = 100,
) -> NcbiConfig:
    return NcbiConfig(
        email=email if email is not None else os.getenv("NCBI_EMAIL", ""),
        tool=tool if tool is not None else os.getenv("NCBI_TOOL", DEFAULT_TOOL),
        api_key=api_key if api_key is not None else os.getenv("NCBI_API_KEY", ""),
        timeout=timeout,
        retries=retries,
        batch_size=batch_size,
    )


def nucleotide_root(archive_root: Path) -> Path:
    return archive_root / "Nucleotide"
