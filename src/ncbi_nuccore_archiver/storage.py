"""Filesystem layout and atomic installation primitives."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import tempfile

from .accessions import bucket_for_accession
from .exceptions import InvalidInputError


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")


def require_archive_root(path: Path) -> Path:
    if not str(path):
        raise InvalidInputError("--archive-root is required")
    resolved = path.expanduser()
    if any(part == ".." for part in resolved.parts):
        raise InvalidInputError(f"archive root must not contain '..': {path}")
    return resolved


def nucleotide_root(archive_root: Path) -> Path:
    return require_archive_root(archive_root) / "Nucleotide"


def record_version_dir(archive_root: Path, base_accession: str, accession_version: str) -> Path:
    return nucleotide_root(archive_root) / "records" / bucket_for_accession(base_accession) / base_accession / accession_version


def snapshots_dir(archive_root: Path, base_accession: str, accession_version: str) -> Path:
    return record_version_dir(archive_root, base_accession, accession_version) / "snapshots"


def collection_dir(archive_root: Path, collection_id: str, slug: str) -> Path:
    return nucleotide_root(archive_root) / "collections" / f"{collection_id}_{slug}"


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_text(path: Path, text: str) -> None:
    atomic_write(path, text.encode("utf-8"))


def latest_complete_snapshot(version_dir: Path) -> Path | None:
    snapshots = version_dir / "snapshots"
    if not snapshots.is_dir():
        return None
    candidates = [
        path
        for path in snapshots.iterdir()
        if path.is_dir() and (path / "complete.json").is_file()
    ]
    return sorted(candidates)[-1] if candidates else None


def newest_snapshot_for_base(archive_root: Path, base_accession: str) -> Path | None:
    base_dir = nucleotide_root(archive_root) / "records" / bucket_for_accession(base_accession) / base_accession
    if not base_dir.is_dir():
        return None
    candidates = []
    for version_dir in base_dir.iterdir():
        if version_dir.is_dir():
            snapshot = latest_complete_snapshot(version_dir)
            if snapshot is not None:
                candidates.append(snapshot)
    return sorted(candidates)[-1] if candidates else None


def stage_snapshot(version_dir: Path, timestamp: str) -> Path:
    staging = version_dir / ".incomplete" / timestamp
    if staging.exists():
        raise FileExistsError(staging)
    staging.mkdir(parents=True)
    return staging


def install_snapshot(staging: Path, version_dir: Path, timestamp: str) -> Path:
    final = version_dir / "snapshots" / timestamp
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists():
        raise FileExistsError(final)
    os.replace(staging, final)
    incomplete_parent = version_dir / ".incomplete"
    if incomplete_parent.is_dir() and not any(incomplete_parent.iterdir()):
        incomplete_parent.rmdir()
    return final


def quarantine_snapshot(staging: Path, version_dir: Path, timestamp: str) -> Path:
    failed = version_dir / "failed" / timestamp
    failed.parent.mkdir(parents=True, exist_ok=True)
    if failed.exists():
        failed = version_dir / "failed" / f"{timestamp}.{os.getpid()}"
    shutil.move(str(staging), failed)
    return failed
