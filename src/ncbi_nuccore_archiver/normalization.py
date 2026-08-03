"""Small parsers and normalization helpers for preserved nuccore payloads."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from typing import Any

from .models import ParsedRecord

DBLINK_RE = re.compile(r"\b(BioProject|BioSample|Assembly):\s*([A-Za-z0-9_.-]+)")
PUBMED_RE = re.compile(r"\bPUBMED\s+(\d+)")
SRA_RE = re.compile(r"\b(SR[ARX]\d+)\b")


def normalize_sequence(sequence: str) -> str:
    return re.sub(r"\s+", "", sequence).upper()


def parse_fasta(content: bytes) -> tuple[str, str]:
    text = content.decode("utf-8")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not lines[0].startswith(">"):
        raise ValueError("FASTA response is missing a header")
    token = lines[0][1:].split()[0]
    return token.upper(), normalize_sequence("".join(lines[1:]))


def _field_after(prefix: str, text: str) -> str:
    for line in text.splitlines():
        if line.startswith(prefix):
            return line[len(prefix) :].strip()
    return ""


def _multiline_field(prefix: str, text: str, stop_prefixes: tuple[str, ...]) -> str:
    lines = text.splitlines()
    values: list[str] = []
    collecting = False
    for line in lines:
        if line.startswith(prefix):
            collecting = True
            values.append(line[len(prefix) :].strip())
            continue
        if collecting:
            if any(line.startswith(stop) for stop in stop_prefixes):
                break
            values.append(line.strip())
    return " ".join(item for item in values if item).strip()


def parse_genbank(content: bytes) -> ParsedRecord:
    text = content.decode("utf-8")
    if "LOCUS" not in text or "ORIGIN" not in text:
        raise ValueError("GenBank response is missing LOCUS or ORIGIN")
    locus = _field_after("LOCUS", text).split()
    version_line = _field_after("VERSION", text)
    accession_version = version_line.split()[0].upper() if version_line else ""
    if not accession_version:
        accession = _field_after("ACCESSION", text).split()
        accession_version = accession[0].upper() if accession else ""
    if not accession_version:
        raise ValueError("GenBank record lacks ACCESSION/VERSION")
    origin = text.split("ORIGIN", 1)[1].split("//", 1)[0]
    sequence = normalize_sequence(re.sub(r"[^A-Za-z]", "", origin))
    length = int(locus[1]) if len(locus) > 1 and locus[1].isdigit() else len(sequence)
    molecule = locus[3] if len(locus) > 3 else ""
    topology = locus[4] if len(locus) > 4 and locus[4] in {"linear", "circular"} else ""
    division_index = 5 if topology else 4
    division = locus[division_index] if len(locus) > division_index else ""
    update_date = locus[division_index + 1] if len(locus) > division_index + 1 else ""
    definition = _multiline_field("DEFINITION", text, ("ACCESSION",))
    organism = _multiline_field("  ORGANISM", text, ("REFERENCE", "FEATURES"))
    taxon_match = re.search(r'/db_xref="taxon:(\d+)"', text)
    bioprojects = tuple(sorted(set(re.findall(r"\bPRJ[DN][A-Z]?\d+\b", text))))
    biosamples = tuple(sorted(set(re.findall(r"\bSAM[NED][A-Z]?\d+\b", text))))
    assemblies = tuple(sorted(set(re.findall(r"\bGC[AF]_\d+\.\d+\b", text))))
    return ParsedRecord(
        accession_version=accession_version,
        base_accession=accession_version.rsplit(".", 1)[0] if "." in accession_version else accession_version,
        sequence=sequence,
        sequence_length=length,
        organism=organism,
        taxid=taxon_match.group(1) if taxon_match else "",
        definition=definition,
        molecule_type=molecule,
        topology=topology,
        genbank_division=division,
        record_update_date=update_date,
        bioproject_accessions=bioprojects,
        biosample_accessions=biosamples,
        sra_accessions=tuple(sorted(set(SRA_RE.findall(text)))),
        pubmed_ids=tuple(sorted(set(PUBMED_RE.findall(text)), key=int)),
        assembly_accessions=assemblies,
    )


def parse_insdseq_xml(content: bytes) -> ParsedRecord:
    root = ET.fromstring(content)
    record = root.find(".//INSDSeq")
    if record is None:
        raise ValueError("INSDSeq XML response contains no INSDSeq record")

    def text(name: str) -> str:
        return (record.findtext(name) or "").strip()

    accession_version = text("INSDSeq_accession-version").upper()
    sequence = normalize_sequence(text("INSDSeq_sequence"))
    length_text = text("INSDSeq_length")
    taxid = ""
    bioprojects: set[str] = set()
    biosamples: set[str] = set()
    pubmed_ids: set[str] = set()
    assemblies: set[str] = set()
    for element in record.iter():
        value = (element.text or "").strip()
        if value.startswith("taxon:"):
            taxid = value.split(":", 1)[1]
        if "BioProject:" in value:
            bioprojects.add(value.split("BioProject:", 1)[1].strip())
        if "BioSample:" in value:
            biosamples.add(value.split("BioSample:", 1)[1].strip())
        if element.tag.endswith("pubmed") and value.isdigit():
            pubmed_ids.add(value)
        assemblies.update(re.findall(r"\bGC[AF]_\d+\.\d+\b", value))
    return ParsedRecord(
        accession_version=accession_version,
        base_accession=accession_version.rsplit(".", 1)[0] if "." in accession_version else accession_version,
        sequence=sequence,
        sequence_length=int(length_text) if length_text.isdigit() else len(sequence),
        organism=text("INSDSeq_organism"),
        taxid=taxid,
        definition=text("INSDSeq_definition"),
        molecule_type=text("INSDSeq_moltype"),
        topology=text("INSDSeq_topology"),
        genbank_division=text("INSDSeq_division"),
        record_create_date=text("INSDSeq_create-date"),
        record_update_date=text("INSDSeq_update-date"),
        bioproject_accessions=tuple(sorted(bioprojects)),
        biosample_accessions=tuple(sorted(biosamples)),
        pubmed_ids=tuple(sorted(pubmed_ids, key=int)),
        assembly_accessions=tuple(sorted(assemblies)),
    )


def parse_summary(content: bytes, accession_version: str) -> dict[str, Any]:
    payload = json.loads(content.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("summary JSON is not an object")
    result = payload.get("result", {})
    if not isinstance(result, dict):
        return {}
    for key, value in result.items():
        if key == "uids":
            continue
        if isinstance(value, dict):
            candidate = str(value.get("accessionversion", value.get("accession", ""))).upper()
            if candidate == accession_version:
                return value
    return {}


def parse_links(content: bytes) -> dict[str, Any]:
    payload = json.loads(content.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("links JSON is not an object")
    return payload


def semicolon(values: tuple[str, ...] | list[str] | set[str]) -> str:
    return ";".join(sorted(str(item) for item in values if str(item)))
