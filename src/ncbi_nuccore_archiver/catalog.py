"""Deterministic shared catalogue rebuilds."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .storage import nucleotide_root

CATALOG_COLUMNS = ("unit_id", "unit_type", "primary_identifier", "title", "path", "retrieved_at", "status")


def rebuild_catalog(archive_root: Path) -> Path:
    rows: list[dict[str, str]] = []
    nuc = nucleotide_root(archive_root)
    records_root = nuc / "records"
    if records_root.is_dir():
        for complete in sorted(records_root.glob("*/*/*/snapshots/*/complete.json")):
            snapshot = complete.parent
            validation = snapshot / "validation.json"
            data = json.loads(validation.read_text(encoding="utf-8")) if validation.is_file() else {}
            normalized = data.get("normalized", {})
            rows.append(
                {
                    "unit_id": snapshot.parent.parent.name,
                    "unit_type": "nucleotide_record_snapshot",
                    "primary_identifier": str(normalized.get("accession_version", snapshot.parent.parent.name)),
                    "title": str(normalized.get("definition", "")),
                    "path": snapshot.relative_to(archive_root).as_posix(),
                    "retrieved_at": snapshot.name,
                    "status": str(data.get("status", "unknown")),
                }
            )
    collections_root = nuc / "collections"
    if collections_root.is_dir():
        for snapshot in sorted(collections_root.glob("*/metadata/snapshot.json")):
            data = json.loads(snapshot.read_text(encoding="utf-8"))
            collection = snapshot.parents[1]
            rows.append(
                {
                    "unit_id": str(data.get("collection_id", collection.name)),
                    "unit_type": "nucleotide_collection",
                    "primary_identifier": str(data.get("collection_id", collection.name)),
                    "title": str(data.get("name", "")),
                    "path": collection.relative_to(archive_root).as_posix(),
                    "retrieved_at": str(data.get("completed_at", data.get("refreshed_at", ""))),
                    "status": "complete",
                }
            )
    bioprojects = archive_root / "BioProjects"
    if bioprojects.is_dir():
        for project in sorted(path for path in bioprojects.iterdir() if path.is_dir()):
            rows.append(
                {
                    "unit_id": project.name,
                    "unit_type": "bioproject_directory",
                    "primary_identifier": project.name,
                    "title": "",
                    "path": project.relative_to(archive_root).as_posix(),
                    "retrieved_at": "",
                    "status": "indexed-only",
                }
            )
    rows = sorted(rows, key=lambda row: (row["unit_type"], row["primary_identifier"], row["path"]))
    catalog_path = archive_root / "catalog.tsv"
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = catalog_path.with_name(".catalog.tsv.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CATALOG_COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(catalog_path)
    return catalog_path
