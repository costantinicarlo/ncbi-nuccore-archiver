"""Typed data models used across the archiver."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class HttpResponse:
    content: bytes
    status: int
    content_type: str
    url: str


@dataclass(frozen=True)
class Resolution:
    requested_accession: str
    resolved_accession_version: str
    base_accession: str
    uid: str
    query: str
    count: int
    raw_search: bytes


@dataclass(frozen=True)
class RecordPayload:
    requested_accession: str
    resolved_accession_version: str
    uid: str
    genbank: bytes
    insdseq_xml: bytes
    fasta: bytes
    summary_json: bytes
    links_json: bytes
    request_parameters: dict[str, dict[str, Any]]
    source_urls: dict[str, str]


@dataclass(frozen=True)
class ParsedRecord:
    accession_version: str
    base_accession: str
    sequence: str
    sequence_length: int
    organism: str = ""
    taxid: str = ""
    definition: str = ""
    molecule_type: str = ""
    topology: str = ""
    genbank_division: str = ""
    record_create_date: str = ""
    record_update_date: str = ""
    bioproject_accessions: tuple[str, ...] = ()
    biosample_accessions: tuple[str, ...] = ()
    sra_accessions: tuple[str, ...] = ()
    pubmed_ids: tuple[str, ...] = ()
    assembly_accessions: tuple[str, ...] = ()


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str
    expected: Any = None
    observed: Any = None
    message: str = ""


@dataclass
class ValidationReport:
    schema_version: str
    status: str
    checks: list[CheckResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    normalized: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ArchiveResult:
    requested_accession: str
    resolved_accession_version: str
    status: str
    snapshot_path: Path | None
    validation_status: str
    event: str = ""
    error_message: str = ""
