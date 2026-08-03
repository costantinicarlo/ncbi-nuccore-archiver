"""Checksum utilities for archived payloads."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import tempfile


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sha256sums(directory: Path, filenames: list[str]) -> dict[str, str]:
    sums = {name: sha256_file(directory / name) for name in filenames}
    text = "".join(f"{digest}  {name}\n" for name, digest in sorted(sums.items()))
    descriptor, temporary = tempfile.mkstemp(dir=directory, prefix=".SHA256SUMS.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, directory / "SHA256SUMS")
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return sums


def read_sha256sums(path: Path) -> dict[str, str]:
    sums: dict[str, str] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            digest, filename = stripped.split(None, 1)
            sums[filename.strip()] = digest
    return sums


def verify_sha256sums(directory: Path) -> list[str]:
    errors = []
    sums_path = directory / "SHA256SUMS"
    if not sums_path.is_file():
        return [f"Missing SHA256SUMS: {sums_path}"]
    for filename, expected in read_sha256sums(sums_path).items():
        path = directory / filename
        if not path.is_file():
            errors.append(f"Missing checksummed file: {path}")
        elif sha256_file(path) != expected:
            errors.append(f"SHA-256 mismatch: {path}")
    return errors
