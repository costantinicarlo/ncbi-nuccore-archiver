"""Collection creation, query freezing, manifest generation, and validation."""

from __future__ import annotations

from datetime import datetime, timezone
import csv
import json
import logging
import os
from pathlib import Path
import shutil
from typing import Iterable, Sequence

from . import __version__
from .accessions import read_accession_lines, slugify, validate_collection_id
from .entrez_client import EntrezClient, search_nuccore_query
from .models import ArchiveResult
from .records import archive_record, snapshot_manifest_row
from .storage import atomic_write, collection_dir, utc_timestamp, write_text

MANIFEST_COLUMNS = (
    "collection_id",
    "requested_accession",
    "resolved_accession_version",
    "base_accession",
    "record_snapshot",
    "organism",
    "taxid",
    "definition",
    "sequence_length",
    "molecule_type",
    "topology",
    "genbank_division",
    "record_create_date",
    "record_update_date",
    "sequence_sha256",
    "genbank_sha256",
    "xml_sha256",
    "fasta_sha256",
    "bioproject_accessions",
    "biosample_accessions",
    "sra_accessions",
    "pubmed_ids",
    "assembly_accessions",
    "retrieval_status",
    "validation_status",
    "error_message",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def write_tsv(path: Path, columns: tuple[str, ...], rows: Iterable[dict[str, str]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    count = 0
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            count += 1
    os.replace(temporary, path)
    return count


def _collection_yaml(collection_id: str, name: str, mode: str, extra: dict[str, object]) -> str:
    fields = {
        "schema_version": "nuccore-collection-v1",
        "collection_id": collection_id,
        "name": name,
        "slug": slugify(name),
        "mode": mode,
        "tool_name": "nuccore-archive",
        "tool_version": __version__,
        **extra,
    }
    lines = []
    for key, value in fields.items():
        if isinstance(value, str):
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'{key}: "{escaped}"')
        else:
            lines.append(f"{key}: {json.dumps(value, sort_keys=True)}")
    return "\n".join(lines) + "\n"


def _load_simple_yaml(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        data[key.strip()] = value
    return data


def _materialize(collection_path: Path, rows: list[dict[str, str]], archive_root: Path, mode: str) -> None:
    if mode == "none":
        return
    destination = collection_path / "materialized"
    destination.mkdir(parents=True, exist_ok=True)
    for row in rows:
        if row["retrieval_status"] not in {"complete", "unchanged"}:
            continue
        source = archive_root / row["record_snapshot"] / "sequence.fasta"
        target = destination / f"{row['resolved_accession_version']}.fasta"
        if target.exists():
            continue
        if mode == "hardlink":
            try:
                os.link(source, target)
            except OSError:
                shutil.copy2(source, target)
        elif mode == "symlink":
            target.symlink_to(source)
        elif mode == "copy":
            shutil.copy2(source, target)
        else:
            raise ValueError(f"unknown materialization mode: {mode}")


def _failed_row(collection_id: str, requested: str, error: str) -> dict[str, str]:
    row = {column: "" for column in MANIFEST_COLUMNS}
    row.update(
        {
            "collection_id": collection_id,
            "requested_accession": requested,
            "retrieval_status": "failed",
            "validation_status": "not-run",
            "error_message": error.replace("\n", " "),
        }
    )
    return row


def _write_failed_accessions(collection_path: Path, rows: list[dict[str, str]]) -> None:
    failed = [row for row in rows if row["retrieval_status"] == "failed"]
    if failed:
        write_tsv(collection_path / "logs" / "failed_accessions.tsv", ("requested_accession", "error_message"), failed)


def create_accession_collection(
    *,
    archive_root: Path,
    collection_id: str,
    name: str,
    accessions_path: Path,
    client: EntrezClient,
    command: Sequence[str],
    dry_run: bool = False,
    materialize: str = "none",
) -> tuple[Path, list[dict[str, str]], dict[str, object]]:
    collection_id = validate_collection_id(collection_id)
    slug = slugify(name)
    target = collection_dir(archive_root, collection_id, slug)
    if target.exists() and not dry_run:
        raise FileExistsError(f"collection already exists: {target}")
    original_content, requested, duplicates = read_accession_lines(accessions_path)
    started = _now_iso()
    if dry_run:
        return target, [], {"status": "dry-run", "requested_records": len(requested), "duplicates": duplicates}
    (target / "metadata" / "raw").mkdir(parents=True, exist_ok=True)
    (target / "metadata" / "derived").mkdir(parents=True, exist_ok=True)
    (target / "logs").mkdir(parents=True, exist_ok=True)
    atomic_write(target / "accessions.requested.txt", original_content)
    write_text(target / "collection.yaml", _collection_yaml(collection_id, name, "accession-list", {"accessions_file": "accessions.requested.txt"}))
    if duplicates:
        duplicate_rows = [{"requested_accession": accession, "line_numbers": ";".join(str(line) for line in lines)} for accession, lines in sorted(duplicates.items())]
        write_tsv(target / "metadata" / "derived" / "duplicate_accessions.tsv", ("requested_accession", "line_numbers"), duplicate_rows)
    cache: dict[str, ArchiveResult] = {}
    rows: list[dict[str, str]] = []
    for index, (_line, requested_accession) in enumerate(requested, start=1):
        logging.info("Collection %s record %d/%d: %s", collection_id, index, len(requested), requested_accession)
        try:
            normalized = requested_accession.upper()
            result = cache.get(normalized)
            if result is None:
                result = archive_record(requested_accession, archive_root, client=client, command=command)
                cache[normalized] = result
            assert result.snapshot_path is not None
            rows.append(snapshot_manifest_row(collection_id, requested_accession, result.snapshot_path, archive_root, result.status))
        except Exception as exc:
            rows.append(_failed_row(collection_id, requested_accession, str(exc)))
    rows = sorted(rows, key=lambda row: (row["resolved_accession_version"] or row["requested_accession"], row["requested_accession"], row["record_snapshot"]))
    write_tsv(target / "manifest.tsv", MANIFEST_COLUMNS, rows)
    snapshot = {
        "schema_version": "nuccore-collection-snapshot-v1",
        "collection_id": collection_id,
        "name": name,
        "mode": "accession-list",
        "created_at": started,
        "completed_at": _now_iso(),
        "requested_count": len(requested),
        "unique_requested_count": len({item.upper() for _line, item in requested}),
        "duplicates": duplicates,
        "record_status_counts": {status: sum(1 for row in rows if row["retrieval_status"] == status) for status in sorted({row["retrieval_status"] for row in rows})},
    }
    write_text(target / "metadata" / "snapshot.json", json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    _write_failed_accessions(target, rows)
    _materialize(target, rows, archive_root, materialize)
    return target, rows, snapshot


def create_query_collection(
    *,
    archive_root: Path,
    collection_id: str,
    name: str,
    term: str,
    client: EntrezClient,
    command: Sequence[str],
    batch_size: int,
    dry_run: bool = False,
    materialize: str = "none",
    allow_existing: bool = False,
) -> tuple[Path, list[dict[str, str]], dict[str, object]]:
    collection_id = validate_collection_id(collection_id)
    slug = slugify(name)
    target = collection_dir(archive_root, collection_id, slug)
    if target.exists() and not dry_run and not allow_existing:
        raise FileExistsError(f"collection already exists: {target}")
    started = _now_iso()
    ids, responses = search_nuccore_query(client, term, batch_size)
    if dry_run:
        return target, [], {"status": "dry-run", "resolved_records": len(ids), "term": term}
    (target / "metadata" / "raw").mkdir(parents=True, exist_ok=True)
    (target / "metadata" / "derived").mkdir(parents=True, exist_ok=True)
    (target / "logs").mkdir(parents=True, exist_ok=True)
    write_text(target / "collection.yaml", _collection_yaml(collection_id, name, "query", {"term": term, "batch_size": batch_size}))
    write_text(target / "accessions.requested.txt", "".join(f"{accession}\n" for accession in ids))
    for index, response in enumerate(responses):
        atomic_write(target / "metadata" / "raw" / f"esearch_{index:05d}.json", response.content)
    rows: list[dict[str, str]] = []
    for index, accession in enumerate(ids, start=1):
        logging.info("Query collection %s record %d/%d: %s", collection_id, index, len(ids), accession)
        try:
            result = archive_record(accession, archive_root, client=client, command=command)
            assert result.snapshot_path is not None
            rows.append(snapshot_manifest_row(collection_id, accession, result.snapshot_path, archive_root, result.status))
        except Exception as exc:
            rows.append(_failed_row(collection_id, accession, str(exc)))
    rows = sorted(rows, key=lambda row: (row["resolved_accession_version"] or row["requested_accession"], row["record_snapshot"]))
    write_tsv(target / "manifest.tsv", MANIFEST_COLUMNS, rows)
    snapshot = {
        "schema_version": "nuccore-collection-snapshot-v1",
        "collection_id": collection_id,
        "name": name,
        "mode": "query",
        "term": term,
        "created_at": started,
        "completed_at": _now_iso(),
        "query_result_count": len(ids),
        "batch_size": batch_size,
        "resolved_accession_versions": ids,
        "raw_query_response_count": len(responses),
        "record_status_counts": {status: sum(1 for row in rows if row["retrieval_status"] == status) for status in sorted({row["retrieval_status"] for row in rows})},
    }
    write_text(target / "metadata" / "snapshot.json", json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    _write_failed_accessions(target, rows)
    _materialize(target, rows, archive_root, materialize)
    return target, rows, snapshot


def refresh_collection(
    collection_path: Path,
    archive_root: Path,
    *,
    client: EntrezClient,
    command: Sequence[str],
    batch_size: int,
    materialize: str = "none",
) -> tuple[Path, list[dict[str, str]], dict[str, object]]:
    if not collection_path.exists():
        raise FileNotFoundError(collection_path)
    stamp = utc_timestamp()
    archive = collection_path / "metadata" / "archive" / stamp
    archive.mkdir(parents=True)
    for relative in ("manifest.tsv", "metadata/snapshot.json", "accessions.requested.txt"):
        path = collection_path / relative
        if path.exists():
            destination = archive / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
    config = _load_simple_yaml(collection_path / "collection.yaml")
    collection_id = config["collection_id"]
    name = config["name"]
    mode = config.get("mode", "accession-list")
    if mode == "query":
        return create_query_collection(
            archive_root=archive_root,
            collection_id=collection_id,
            name=name,
            term=config["term"],
            client=client,
            command=command,
            batch_size=batch_size,
            dry_run=False,
            materialize=materialize,
            allow_existing=True,
        )
    temp_accessions = collection_path / "accessions.requested.txt"
    # Rebuild in place after preserving prior collection-level products.
    original_content, requested, duplicates = read_accession_lines(temp_accessions)
    rows: list[dict[str, str]] = []
    for _line, accession in requested:
        try:
            result = archive_record(accession, archive_root, client=client, command=command)
            assert result.snapshot_path is not None
            rows.append(snapshot_manifest_row(collection_id, accession, result.snapshot_path, archive_root, result.status))
        except Exception as exc:
            rows.append(_failed_row(collection_id, accession, str(exc)))
    rows = sorted(rows, key=lambda row: (row["resolved_accession_version"] or row["requested_accession"], row["record_snapshot"]))
    write_tsv(collection_path / "manifest.tsv", MANIFEST_COLUMNS, rows)
    snapshot = {
        "schema_version": "nuccore-collection-snapshot-v1",
        "collection_id": collection_id,
        "name": name,
        "mode": mode,
        "refreshed_at": _now_iso(),
        "archive_previous_snapshot": archive.relative_to(archive_root).as_posix(),
        "requested_count": len(requested),
        "duplicates": duplicates,
        "record_status_counts": {status: sum(1 for row in rows if row["retrieval_status"] == status) for status in sorted({row["retrieval_status"] for row in rows})},
    }
    atomic_write(collection_path / "accessions.requested.txt", original_content)
    write_text(collection_path / "metadata" / "snapshot.json", json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    _write_failed_accessions(collection_path, rows)
    _materialize(collection_path, rows, archive_root, materialize)
    return collection_path, rows, snapshot


def validate_collection(path: Path, archive_root: Path) -> list[str]:
    errors = []
    manifest = path / "manifest.tsv"
    snapshot = path / "metadata" / "snapshot.json"
    config = path / "collection.yaml"
    for required in (manifest, snapshot, config, path / "accessions.requested.txt"):
        if not required.is_file():
            errors.append(f"Missing file: {required}")
    if errors:
        return errors
    with manifest.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if tuple(reader.fieldnames or ()) != MANIFEST_COLUMNS:
            errors.append("manifest.tsv header does not match schema")
        for row in reader:
            if row.get("retrieval_status") in {"complete", "unchanged"}:
                snapshot_path = archive_root / row["record_snapshot"]
                from .validation import validate_snapshot

                errors.extend(validate_snapshot(snapshot_path))
    return errors
