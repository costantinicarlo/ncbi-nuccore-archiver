"""Accession parsing and input-file handling."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from .exceptions import InvalidInputError

ACCESSION_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,24}(?:\.\d+)?$")
COLLECTION_ID_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,40}$")
SLUG_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Accession:
    original: str
    normalized: str
    base: str
    version: str | None


def normalize_accession(value: str) -> Accession:
    original = value.strip()
    if not original:
        raise InvalidInputError("accession is empty")
    if any(separator in original for separator in ("/", "\\", "\0")):
        raise InvalidInputError(f"accession contains a path separator: {original!r}")
    normalized = original.upper()
    if re.match(r"^GC[AF]_", normalized):
        raise InvalidInputError(f"{original} is an assembly accession; use an assembly-specific tool")
    if normalized.startswith("PRJ"):
        raise InvalidInputError(f"{original} is a BioProject accession; use sra-bioproject for BioProject work")
    if normalized.startswith(("SAMN", "SAMEA", "SAMD")):
        raise InvalidInputError(f"{original} is a BioSample accession, not a nucleotide record")
    if re.match(r"^SR[ARX]\d+", normalized):
        raise InvalidInputError(f"{original} is an SRA accession, not a nucleotide record")
    if not ACCESSION_RE.match(normalized):
        raise InvalidInputError(f"invalid nucleotide accession syntax: {original!r}")
    if "." in normalized:
        base, version = normalized.rsplit(".", 1)
    else:
        base, version = normalized, None
    return Accession(original=original, normalized=normalized, base=base, version=version)


def bucket_for_accession(base_accession: str) -> str:
    return base_accession[:2].upper()


def slugify(name: str) -> str:
    slug = SLUG_RE.sub("_", name.strip().lower()).strip("_")
    if not slug:
        raise InvalidInputError("collection name does not contain filesystem-safe characters")
    return slug


def validate_collection_id(collection_id: str) -> str:
    normalized = collection_id.strip().upper()
    if normalized != collection_id.strip():
        raise InvalidInputError("collection IDs must already be uppercase")
    if not COLLECTION_ID_RE.match(normalized):
        raise InvalidInputError(f"invalid collection ID: {collection_id!r}")
    return normalized


def read_accession_lines(path: Path) -> tuple[bytes, list[tuple[int, str]], dict[str, list[int]]]:
    content = path.read_bytes()
    requested: list[tuple[int, str]] = []
    occurrences: dict[str, list[int]] = {}
    for line_number, raw in enumerate(content.decode("utf-8").splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        accession = normalize_accession(stripped).normalized
        requested.append((line_number, stripped))
        occurrences.setdefault(accession, []).append(line_number)
    duplicates = {accession: lines for accession, lines in occurrences.items() if len(lines) > 1}
    return content, requested, duplicates
