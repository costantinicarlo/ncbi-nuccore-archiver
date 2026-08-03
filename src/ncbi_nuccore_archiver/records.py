"""Record retrieval, validation, and immutable snapshot installation."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
import logging
import platform
from pathlib import Path
import sys
from typing import Sequence

from . import __version__
from .accessions import normalize_accession
from .checksums import sha256_file, write_sha256sums
from .entrez_client import EntrezClient, resolve_accession
from .exceptions import ResolutionError, ValidationError
from .logging import redact_command
from .models import ArchiveResult, RecordPayload
from .storage import (
    install_snapshot,
    latest_complete_snapshot,
    newest_snapshot_for_base,
    quarantine_snapshot,
    record_version_dir,
    stage_snapshot,
    utc_timestamp,
    write_text,
)
from .validation import validate_payload, validate_snapshot, validation_to_json

PAYLOAD_FILES = ["record.gb", "record.insdseq.xml", "sequence.fasta", "summary.json", "links.json", "provenance.json", "validation.json", "complete.json"]
CONTENT_FILES = ["record.gb", "record.insdseq.xml", "sequence.fasta", "summary.json", "links.json"]
LINK_DATABASES = ("bioproject", "biosample", "sra", "pubmed", "taxonomy", "gene", "protein", "assembly")


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _source_url(response) -> str:
    return EntrezClient.public_url(response.url)


def retrieve_record_payload(client: EntrezClient, requested: str) -> RecordPayload:
    accession = normalize_accession(requested)
    resolution = resolve_accession(client, accession.normalized)
    if accession.version and resolution.resolved_accession_version != accession.normalized:
        raise ResolutionError(
            f"Requested exact accession-version {accession.normalized} but NCBI resolved {resolution.resolved_accession_version}"
        )
    logging.info("Resolved %s to %s", requested, resolution.resolved_accession_version)
    gb = client.efetch(db="nuccore", id=resolution.resolved_accession_version, rettype="gbwithparts", retmode="text")
    xml = client.efetch(db="nuccore", id=resolution.resolved_accession_version, rettype="gbc", retmode="xml")
    fasta = client.efetch(db="nuccore", id=resolution.resolved_accession_version, rettype="fasta", retmode="text")
    summary = client.esummary(db="nuccore", id=resolution.resolved_accession_version, retmode="json")
    links_by_db = {}
    source_urls = {
        "esearch_accession": _source_url(type(summary)(resolution.raw_search, 200, "application/json", "entrez:esearch")),
        "record.gb": _source_url(gb),
        "record.insdseq.xml": _source_url(xml),
        "sequence.fasta": _source_url(fasta),
        "summary.json": _source_url(summary),
    }
    request_parameters = {
        "resolve": {"db": "nuccore", "term": resolution.query, "retmode": "json", "idtype": "acc"},
        "record.gb": {"db": "nuccore", "id": resolution.resolved_accession_version, "rettype": "gbwithparts", "retmode": "text"},
        "record.insdseq.xml": {"db": "nuccore", "id": resolution.resolved_accession_version, "rettype": "gbc", "retmode": "xml"},
        "sequence.fasta": {"db": "nuccore", "id": resolution.resolved_accession_version, "rettype": "fasta", "retmode": "text"},
        "summary.json": {"db": "nuccore", "id": resolution.resolved_accession_version, "retmode": "json"},
    }
    for database in LINK_DATABASES:
        response = client.elink(dbfrom="nuccore", db=database, id=resolution.uid, retmode="json")
        links_by_db[database] = json.loads(response.content.decode("utf-8"))
        source_urls[f"links.{database}"] = _source_url(response)
        request_parameters[f"links.{database}"] = {"dbfrom": "nuccore", "db": database, "id": resolution.uid, "retmode": "json"}
    links = {
        "schema_version": "nuccore-links-v1",
        "resolved_accession_version": resolution.resolved_accession_version,
        "entrez_uid": resolution.uid,
        "explicit_ncbi_links": links_by_db,
        "parsed_from_record": {},
        "inferred_or_text_discovered": {},
    }
    return RecordPayload(
        requested_accession=accession.normalized,
        resolved_accession_version=resolution.resolved_accession_version,
        uid=resolution.uid,
        genbank=gb.content,
        insdseq_xml=xml.content,
        fasta=fasta.content,
        summary_json=summary.content,
        links_json=(json.dumps(links, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        request_parameters=request_parameters,
        source_urls=source_urls,
    )


def _payload_hashes(path: Path) -> dict[str, str]:
    return {filename: sha256_file(path / filename) for filename in CONTENT_FILES if (path / filename).is_file()}


def _staged_hashes(staging: Path) -> dict[str, str]:
    return {filename: sha256_file(staging / filename) for filename in CONTENT_FILES}


def _write_event(version_dir: Path, event: dict[str, object]) -> Path:
    events = version_dir / "events"
    path = events / f"{event['checked_at']}.json"
    write_text(path, json.dumps(event, indent=2, sort_keys=True) + "\n")
    return path


def _write_payload_files(staging: Path, payload: RecordPayload) -> None:
    (staging / "record.gb.part").write_bytes(payload.genbank)
    (staging / "record.gb.part").replace(staging / "record.gb")
    (staging / "record.insdseq.xml.part").write_bytes(payload.insdseq_xml)
    (staging / "record.insdseq.xml.part").replace(staging / "record.insdseq.xml")
    (staging / "sequence.fasta.part").write_bytes(payload.fasta)
    (staging / "sequence.fasta.part").replace(staging / "sequence.fasta")
    (staging / "summary.json.part").write_bytes(payload.summary_json)
    (staging / "summary.json.part").replace(staging / "summary.json")
    (staging / "links.json.part").write_bytes(payload.links_json)
    (staging / "links.json.part").replace(staging / "links.json")


def archive_record(
    requested: str,
    archive_root: Path,
    *,
    client: EntrezClient,
    command: Sequence[str] = (),
    dry_run: bool = False,
) -> ArchiveResult:
    payload = retrieve_record_payload(client, requested)
    if dry_run:
        return ArchiveResult(
            requested_accession=payload.requested_accession,
            resolved_accession_version=payload.resolved_accession_version,
            status="dry-run",
            snapshot_path=None,
            validation_status="not-run",
            event="resolved",
        )
    base = payload.resolved_accession_version.rsplit(".", 1)[0]
    version_dir = record_version_dir(archive_root, base, payload.resolved_accession_version)
    timestamp = utc_timestamp()
    staging = stage_snapshot(version_dir, timestamp)
    started = _now_iso()
    try:
        _write_payload_files(staging, payload)
        report, parsed = validate_payload(payload)
        (staging / "validation.json.part").write_bytes(validation_to_json(report))
        (staging / "validation.json.part").replace(staging / "validation.json")
        completed = _now_iso()
        provenance = {
            "schema_version": "nuccore-record-provenance-v1",
            "tool_name": "nuccore-archive",
            "tool_version": __version__,
            "retrieval_started_at": started,
            "retrieval_completed_at": completed,
            "requested_accession": payload.requested_accession,
            "resolved_accession_version": payload.resolved_accession_version,
            "entrez_uid": payload.uid,
            "ncbi_database": "nuccore",
            "retrieval_methods": ["esearch", "efetch", "esummary", "elink"],
            "request_parameters": payload.request_parameters,
            "source_endpoints": payload.source_urls,
            "host_platform": platform.platform(),
            "python_version": platform.python_version(),
            "command": redact_command(command),
            "status": report.status,
        }
        (staging / "provenance.json.part").write_bytes((json.dumps(provenance, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        (staging / "provenance.json.part").replace(staging / "provenance.json")
        if report.status != "pass":
            failed = quarantine_snapshot(staging, version_dir, timestamp)
            raise ValidationError(f"{payload.resolved_accession_version} failed validation and was quarantined at {failed}")
        latest = latest_complete_snapshot(version_dir)
        event = "new-snapshot"
        if latest is not None and _payload_hashes(latest) == _staged_hashes(staging):
            checked_at = utc_timestamp()
            _write_event(
                version_dir,
                {
                    "schema_version": "nuccore-record-event-v1",
                    "checked_at": checked_at,
                    "requested_accession": payload.requested_accession,
                    "resolved_accession_version": payload.resolved_accession_version,
                    "status": "unchanged",
                    "latest_snapshot": latest.relative_to(archive_root).as_posix(),
                    "payload_hashes": _payload_hashes(latest),
                },
            )
            import shutil

            shutil.rmtree(staging)
            return ArchiveResult(payload.requested_accession, payload.resolved_accession_version, "unchanged", latest, "pass", "unchanged")
        previous_base_snapshot = newest_snapshot_for_base(archive_root, base)
        if previous_base_snapshot is not None and previous_base_snapshot.parent.parent.name != payload.resolved_accession_version:
            event = "sequence-version-changed"
        elif latest is not None:
            previous_hashes = _payload_hashes(latest)
            new_hashes = _staged_hashes(staging)
            if previous_hashes.get("sequence.fasta") == new_hashes.get("sequence.fasta"):
                event = "annotation-record-changed"
            else:
                event = "sequence-content-changed"
        complete = {
            "schema_version": "nuccore-record-complete-v1",
            "completed_at": completed,
            "resolved_accession_version": payload.resolved_accession_version,
            "validation_status": "pass",
            "event": event,
            "sequence_sha256": report.normalized.get("sequence_sha256"),
            "record": asdict(parsed),
        }
        write_text(staging / "complete.json", json.dumps(complete, indent=2, sort_keys=True) + "\n")
        write_sha256sums(staging, PAYLOAD_FILES)
        installed = install_snapshot(staging, version_dir, timestamp)
        validate_errors = validate_snapshot(installed)
        if validate_errors:
            raise ValidationError("; ".join(validate_errors))
        logging.info("Installed snapshot %s", installed)
        return ArchiveResult(payload.requested_accession, payload.resolved_accession_version, "complete", installed, "pass", event)
    except Exception:
        if staging.exists():
            quarantine_snapshot(staging, version_dir, timestamp)
        raise


def resolve_snapshot_path(accession_or_path: str, archive_root: Path | None = None) -> Path:
    candidate = Path(accession_or_path)
    if candidate.exists():
        return candidate
    if archive_root is None:
        raise FileNotFoundError(accession_or_path)
    accession = normalize_accession(accession_or_path)
    if accession.version is None:
        base_snapshot = newest_snapshot_for_base(archive_root, accession.base)
        if base_snapshot is None:
            raise FileNotFoundError(accession_or_path)
        return base_snapshot
    version_dir = record_version_dir(archive_root, accession.base, accession.normalized)
    latest = latest_complete_snapshot(version_dir)
    if latest is None:
        raise FileNotFoundError(accession_or_path)
    return latest


def snapshot_manifest_row(collection_id: str, requested_accession: str, snapshot: Path, archive_root: Path, status: str = "complete", error_message: str = "") -> dict[str, str]:
    validation = json.loads((snapshot / "validation.json").read_text(encoding="utf-8"))
    normalized = validation.get("normalized", {})
    hashes = {filename: sha256_file(snapshot / filename) for filename in CONTENT_FILES if (snapshot / filename).is_file()}
    from .normalization import semicolon

    return {
        "collection_id": collection_id,
        "requested_accession": requested_accession,
        "resolved_accession_version": str(normalized.get("accession_version", "")),
        "base_accession": str(normalized.get("base_accession", "")),
        "record_snapshot": snapshot.relative_to(archive_root).as_posix(),
        "organism": str(normalized.get("organism", "")),
        "taxid": str(normalized.get("taxid", "")),
        "definition": str(normalized.get("definition", "")),
        "sequence_length": str(normalized.get("sequence_length", "")),
        "molecule_type": str(normalized.get("molecule_type", "")),
        "topology": str(normalized.get("topology", "")),
        "genbank_division": str(normalized.get("genbank_division", "")),
        "record_create_date": str(normalized.get("record_create_date", "")),
        "record_update_date": str(normalized.get("record_update_date", "")),
        "sequence_sha256": str(normalized.get("sequence_sha256", "")),
        "genbank_sha256": hashes.get("record.gb", ""),
        "xml_sha256": hashes.get("record.insdseq.xml", ""),
        "fasta_sha256": hashes.get("sequence.fasta", ""),
        "bioproject_accessions": semicolon(normalized.get("bioproject_accessions", [])),
        "biosample_accessions": semicolon(normalized.get("biosample_accessions", [])),
        "sra_accessions": semicolon(normalized.get("sra_accessions", [])),
        "pubmed_ids": semicolon(normalized.get("pubmed_ids", [])),
        "assembly_accessions": semicolon(normalized.get("assembly_accessions", [])),
        "retrieval_status": status,
        "validation_status": str(validation.get("status", "")),
        "error_message": error_message,
    }
