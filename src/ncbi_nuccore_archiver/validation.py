"""Record and archive validation."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any

from .checksums import sha256_bytes, verify_sha256sums
from .models import CheckResult, ParsedRecord, RecordPayload, ValidationReport
from .normalization import parse_fasta, parse_genbank, parse_insdseq_xml, parse_links, parse_summary

VALIDATION_SCHEMA_VERSION = "nuccore-record-validation-v1"


def _check(name: str, ok: bool, expected: Any = None, observed: Any = None, message: str = "") -> CheckResult:
    return CheckResult(name=name, status="pass" if ok else "fail", expected=expected, observed=observed, message=message)


def validate_payload(payload: RecordPayload) -> tuple[ValidationReport, ParsedRecord]:
    checks: list[CheckResult] = []
    warnings: list[str] = []
    failures: list[str] = []
    parsed_gb = parse_genbank(payload.genbank)
    parsed_xml = parse_insdseq_xml(payload.insdseq_xml)
    fasta_accession, fasta_sequence = parse_fasta(payload.fasta)
    parse_links(payload.links_json)
    summary = parse_summary(payload.summary_json, payload.resolved_accession_version)
    requested_is_expected = (
        payload.requested_accession == payload.resolved_accession_version
        or payload.requested_accession == payload.resolved_accession_version.rsplit(".", 1)[0]
    )
    checks.append(_check("requested_accession_resolves_uniquely", requested_is_expected, payload.requested_accession, payload.resolved_accession_version))
    for source_name, observed in (
        ("genbank_identity", parsed_gb.accession_version),
        ("xml_identity", parsed_xml.accession_version),
        ("fasta_identity", fasta_accession),
    ):
        checks.append(_check(source_name, observed == payload.resolved_accession_version, payload.resolved_accession_version, observed))
    summary_identity = str(summary.get("accessionversion", "")).upper()
    checks.append(_check("summary_identity", summary_identity in ("", payload.resolved_accession_version), payload.resolved_accession_version, summary_identity, "empty summary accessionversion is tolerated"))
    checks.append(_check("genbank_xml_length_agree", parsed_gb.sequence_length == parsed_xml.sequence_length, parsed_gb.sequence_length, parsed_xml.sequence_length))
    checks.append(_check("genbank_fasta_length_agree", parsed_gb.sequence_length == len(fasta_sequence), parsed_gb.sequence_length, len(fasta_sequence)))
    if "slen" in summary:
        checks.append(_check("summary_length_agrees", int(summary["slen"]) == parsed_gb.sequence_length, parsed_gb.sequence_length, summary.get("slen")))
    checks.append(_check("genbank_xml_sequence_agree", parsed_gb.sequence == parsed_xml.sequence, sha256_bytes(parsed_gb.sequence.encode()), sha256_bytes(parsed_xml.sequence.encode())))
    checks.append(_check("genbank_fasta_sequence_agree", parsed_gb.sequence == fasta_sequence, sha256_bytes(parsed_gb.sequence.encode()), sha256_bytes(fasta_sequence.encode())))
    for filename, content in (
        ("record.gb", payload.genbank),
        ("record.insdseq.xml", payload.insdseq_xml),
        ("sequence.fasta", payload.fasta),
        ("summary.json", payload.summary_json),
        ("links.json", payload.links_json),
    ):
        checks.append(_check(f"{filename}_non_empty", bool(content), True, bool(content)))
    for check in checks:
        if check.status != "pass":
            failures.append(check.name)
    normalized = {
        "accession_version": parsed_gb.accession_version,
        "base_accession": parsed_gb.base_accession,
        "organism": parsed_xml.organism or parsed_gb.organism,
        "taxid": parsed_xml.taxid or parsed_gb.taxid,
        "definition": parsed_xml.definition or parsed_gb.definition,
        "sequence_length": parsed_gb.sequence_length,
        "molecule_type": parsed_xml.molecule_type or parsed_gb.molecule_type,
        "topology": parsed_xml.topology or parsed_gb.topology,
        "genbank_division": parsed_xml.genbank_division or parsed_gb.genbank_division,
        "record_create_date": parsed_xml.record_create_date or parsed_gb.record_create_date,
        "record_update_date": parsed_xml.record_update_date or parsed_gb.record_update_date,
        "sequence_sha256": sha256_bytes(parsed_gb.sequence.encode("ascii")),
        "normalization": {
            "sequence": "uppercase letters only; whitespace and GenBank ORIGIN coordinates removed",
            "multi_value_separator": ";",
        },
        "bioproject_accessions": sorted(set(parsed_gb.bioproject_accessions) | set(parsed_xml.bioproject_accessions)),
        "biosample_accessions": sorted(set(parsed_gb.biosample_accessions) | set(parsed_xml.biosample_accessions)),
        "sra_accessions": sorted(set(parsed_gb.sra_accessions) | set(parsed_xml.sra_accessions)),
        "pubmed_ids": sorted(set(parsed_gb.pubmed_ids) | set(parsed_xml.pubmed_ids), key=int),
        "assembly_accessions": sorted(set(parsed_gb.assembly_accessions) | set(parsed_xml.assembly_accessions)),
    }
    return ValidationReport(
        schema_version=VALIDATION_SCHEMA_VERSION,
        status="pass" if not failures else "fail",
        checks=checks,
        warnings=warnings,
        failures=failures,
        normalized=normalized,
    ), parsed_gb


def validation_to_json(report: ValidationReport) -> bytes:
    data = {
        "schema_version": report.schema_version,
        "status": report.status,
        "checks": [asdict(check) for check in report.checks],
        "warnings": report.warnings,
        "failures": report.failures,
        "normalized": report.normalized,
    }
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")


def validate_snapshot(path: Path) -> list[str]:
    errors = []
    required = [
        "record.gb",
        "record.insdseq.xml",
        "sequence.fasta",
        "summary.json",
        "links.json",
        "provenance.json",
        "validation.json",
        "SHA256SUMS",
        "complete.json",
    ]
    for filename in required:
        if not (path / filename).is_file():
            errors.append(f"Missing file: {path / filename}")
    if errors:
        return errors
    errors.extend(verify_sha256sums(path))
    validation = json.loads((path / "validation.json").read_text(encoding="utf-8"))
    if validation.get("status") != "pass":
        errors.append(f"Validation status is not pass: {path}")
    return errors
