"""Command-line interface for NCBI nuccore archives."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys

from .catalog import rebuild_catalog
from .collections import create_accession_collection, create_query_collection, refresh_collection, validate_collection
from .config import ncbi_config
from .entrez_client import EntrezClient
from .exceptions import InvalidInputError, NuccoreArchiverError, RetrievalError, ValidationError
from .logging import configure_logging
from .records import archive_record, resolve_snapshot_path
from .storage import collection_dir, nucleotide_root
from .validation import validate_snapshot


def positive_integer(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected an integer, got {value!r}") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--archive-root", type=Path, required=True, help="NCBI archive root, for example /Volumes/Bioinfo-1/NCBI")
    parser.add_argument("--email", default=None, help="NCBI contact email, or NCBI_EMAIL")
    parser.add_argument("--tool", default=None, help="NCBI tool identifier, or NCBI_TOOL")
    parser.add_argument("--api-key", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--batch-size", type=positive_integer, default=100, help="Entrez query page size")
    parser.add_argument("--timeout", type=positive_integer, default=60, help="request timeout in seconds")
    parser.add_argument("--retries", type=positive_integer, default=4, help="request attempts for transient failures")
    parser.add_argument("--dry-run", action="store_true", help="resolve from NCBI without writing archive files")
    parser.add_argument("--log-level", default="INFO", choices=("DEBUG", "INFO", "WARNING", "ERROR"))
    parser.add_argument("--json", action="store_true", help="print a machine-readable summary")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nuccore-archive",
        description="Archive immutable NCBI Nucleotide/nuccore record snapshots and collections.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    record = subparsers.add_parser("record", help="record-level operations")
    record_sub = record.add_subparsers(dest="record_command", required=True)
    for name, help_text in (("fetch", "fetch a nucleotide record snapshot"), ("refresh", "explicitly check and refresh a record")):
        fetch = record_sub.add_parser(name, help=help_text)
        fetch.add_argument("accession", help="nucleotide accession or accession.version")
        add_common(fetch)
        fetch.set_defaults(handler=run_record_fetch)
    record_validate = record_sub.add_parser("validate", help="validate a record snapshot")
    record_validate.add_argument("accession_or_path")
    record_validate.add_argument("--archive-root", type=Path, help="archive root when validating by accession")
    record_validate.set_defaults(handler=run_record_validate)

    collection = subparsers.add_parser("collection", help="collection-level operations")
    collection_sub = collection.add_subparsers(dest="collection_command", required=True)
    create = collection_sub.add_parser("create", help="create a collection from an accession file")
    create.add_argument("--collection-id", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--accessions", type=Path, required=True)
    create.add_argument("--materialize", choices=("none", "hardlink", "symlink", "copy"), default="none")
    add_common(create)
    create.set_defaults(handler=run_collection_create)
    query = collection_sub.add_parser("query", help="create a collection from a frozen NCBI query")
    query.add_argument("--collection-id", required=True)
    query.add_argument("--name", required=True)
    query.add_argument("--term", required=True)
    query.add_argument("--materialize", choices=("none", "hardlink", "symlink", "copy"), default="none")
    add_common(query)
    query.set_defaults(handler=run_collection_query)
    refresh = collection_sub.add_parser("refresh", help="refresh an existing collection while preserving prior products")
    refresh.add_argument("collection_path_or_id")
    refresh.add_argument("--materialize", choices=("none", "hardlink", "symlink", "copy"), default="none")
    add_common(refresh)
    refresh.set_defaults(handler=run_collection_refresh)
    collection_validate = collection_sub.add_parser("validate", help="validate a collection")
    collection_validate.add_argument("collection_path_or_id")
    collection_validate.add_argument("--archive-root", type=Path, required=True)
    collection_validate.set_defaults(handler=run_collection_validate)

    catalog = subparsers.add_parser("catalog", help="catalogue operations")
    catalog_sub = catalog.add_subparsers(dest="catalog_command", required=True)
    catalog_rebuild = catalog_sub.add_parser("rebuild", help="rebuild NCBI/catalog.tsv")
    catalog_rebuild.add_argument("--archive-root", type=Path, required=True)
    catalog_rebuild.set_defaults(handler=run_catalog_rebuild)

    validate = subparsers.add_parser("validate", help="validate a snapshot or collection path")
    validate.add_argument("path", type=Path)
    validate.add_argument("--archive-root", type=Path, required=True)
    validate.set_defaults(handler=run_validate)
    return parser


def client_from_args(args: argparse.Namespace) -> EntrezClient:
    config = ncbi_config(
        email=args.email,
        tool=args.tool,
        api_key=args.api_key,
        timeout=args.timeout,
        retries=args.retries,
        batch_size=args.batch_size,
    )
    return EntrezClient(
        email=config.email,
        tool=config.tool,
        api_key=config.api_key,
        timeout=config.timeout,
        retries=config.retries,
    )


def _record_log(args: argparse.Namespace) -> Path | None:
    if getattr(args, "dry_run", False):
        return None
    return nucleotide_root(args.archive_root) / "logs" / "record.log"


def run_record_fetch(args: argparse.Namespace) -> int:
    configure_logging(_record_log(args), args.log_level)
    result = archive_record(args.accession, args.archive_root, client=client_from_args(args), command=sys.argv, dry_run=args.dry_run)
    summary = {
        "requested_accession": result.requested_accession,
        "resolved_accession_version": result.resolved_accession_version,
        "status": result.status,
        "event": result.event,
        "snapshot_path": str(result.snapshot_path) if result.snapshot_path else "",
    }
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(f"{result.status}: {result.resolved_accession_version}")
        if result.snapshot_path:
            print(result.snapshot_path)
    return 0


def run_record_validate(args: argparse.Namespace) -> int:
    snapshot = resolve_snapshot_path(args.accession_or_path, args.archive_root)
    errors = validate_snapshot(snapshot)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 5
    print(f"Snapshot is valid: {snapshot}")
    return 0


def run_collection_create(args: argparse.Namespace) -> int:
    if not args.accessions.is_file():
        raise FileNotFoundError(args.accessions)
    configure_logging(None if args.dry_run else nucleotide_root(args.archive_root) / "logs" / "collection.log", args.log_level)
    path, rows, snapshot = create_accession_collection(
        archive_root=args.archive_root,
        collection_id=args.collection_id,
        name=args.name,
        accessions_path=args.accessions,
        client=client_from_args(args),
        command=sys.argv,
        dry_run=args.dry_run,
        materialize=args.materialize,
    )
    if args.json:
        print(json.dumps({"collection_path": str(path), "snapshot": snapshot}, indent=2, sort_keys=True))
    else:
        print(f"collection: {path}")
        print(f"records: {len(rows)}")
    return 4 if any(row.get("retrieval_status") == "failed" for row in rows) else 0


def run_collection_query(args: argparse.Namespace) -> int:
    configure_logging(None if args.dry_run else nucleotide_root(args.archive_root) / "logs" / "collection.log", args.log_level)
    path, rows, snapshot = create_query_collection(
        archive_root=args.archive_root,
        collection_id=args.collection_id,
        name=args.name,
        term=args.term,
        client=client_from_args(args),
        command=sys.argv,
        batch_size=args.batch_size,
        dry_run=args.dry_run,
        materialize=args.materialize,
    )
    if args.json:
        print(json.dumps({"collection_path": str(path), "snapshot": snapshot}, indent=2, sort_keys=True))
    else:
        print(f"collection: {path}")
        print(f"records: {len(rows) if rows else snapshot.get('resolved_records', 0)}")
    return 4 if any(row.get("retrieval_status") == "failed" for row in rows) else 0


def _resolve_collection(value: str, archive_root: Path) -> Path:
    path = Path(value)
    if path.exists():
        return path
    matches = sorted((nucleotide_root(archive_root) / "collections").glob(f"{value}_*"))
    if len(matches) != 1:
        raise FileNotFoundError(f"{value} did not identify one collection")
    return matches[0]


def run_collection_refresh(args: argparse.Namespace) -> int:
    configure_logging(None if args.dry_run else nucleotide_root(args.archive_root) / "logs" / "collection.log", args.log_level)
    path = _resolve_collection(args.collection_path_or_id, args.archive_root)
    if args.dry_run:
        summary = {"status": "dry-run", "collection_path": str(path), "would_archive_previous_metadata": str(path / "metadata" / "archive")}
        if args.json:
            print(json.dumps(summary, indent=2, sort_keys=True))
        else:
            print(f"dry-run: would refresh {path}")
        return 0
    refreshed, rows, snapshot = refresh_collection(
        path,
        args.archive_root,
        client=client_from_args(args),
        command=sys.argv,
        batch_size=args.batch_size,
        materialize=args.materialize,
    )
    if args.json:
        print(json.dumps({"collection_path": str(refreshed), "snapshot": snapshot}, indent=2, sort_keys=True))
    else:
        print(f"refreshed: {refreshed}")
        print(f"records: {len(rows)}")
    return 4 if any(row.get("retrieval_status") == "failed" for row in rows) else 0


def run_collection_validate(args: argparse.Namespace) -> int:
    path = _resolve_collection(args.collection_path_or_id, args.archive_root)
    errors = validate_collection(path, args.archive_root)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 5
    print(f"Collection is valid: {path}")
    return 0


def run_catalog_rebuild(args: argparse.Namespace) -> int:
    path = rebuild_catalog(args.archive_root)
    print(f"Catalogue rebuilt: {path}")
    return 0


def run_validate(args: argparse.Namespace) -> int:
    path = args.path
    if (path / "collection.yaml").exists():
        errors = validate_collection(path, args.archive_root)
    else:
        errors = validate_snapshot(path)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 5
    print(f"Archive unit is valid: {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)


def entrypoint() -> None:
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        raise SystemExit(130)
    except (argparse.ArgumentError, InvalidInputError, ValueError, FileExistsError) as exc:
        logging.error("Invalid input: %s", exc)
        raise SystemExit(2)
    except ValidationError as exc:
        logging.error("Validation failed: %s", exc)
        raise SystemExit(5)
    except RetrievalError as exc:
        logging.error("Retrieval failed: %s", exc)
        raise SystemExit(3)
    except NuccoreArchiverError as exc:
        logging.error("%s", exc)
        raise SystemExit(1)
    except Exception as exc:
        logging.exception("Fatal error: %s", exc)
        raise SystemExit(1)
