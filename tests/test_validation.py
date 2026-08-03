import json
from pathlib import Path

import pytest

from ncbi_nuccore_archiver.models import RecordPayload
from ncbi_nuccore_archiver.validation import validate_payload

FIXTURES = Path(__file__).parent / "fixtures"


def payload(**overrides) -> RecordPayload:
    data = dict(
        requested_accession="MW179559",
        resolved_accession_version="MW179559.1",
        uid="12345",
        genbank=(FIXTURES / "mw179559.gb").read_bytes(),
        insdseq_xml=(FIXTURES / "mw179559.xml").read_bytes(),
        fasta=(FIXTURES / "mw179559.fasta").read_bytes(),
        summary_json=json.dumps({"result": {"uids": ["12345"], "12345": {"accessionversion": "MW179559.1", "slen": 20}}}).encode(),
        links_json=json.dumps({"schema_version": "nuccore-links-v1", "explicit_ncbi_links": {}}).encode(),
        request_parameters={},
        source_urls={},
    )
    data.update(overrides)
    return RecordPayload(**data)


def test_validates_cross_format_record_identity_and_sequence() -> None:
    report, parsed = validate_payload(payload())
    assert report.status == "pass"
    assert parsed.accession_version == "MW179559.1"
    assert report.normalized["sequence_length"] == 20
    assert report.normalized["taxid"] == "7165"


def test_detects_fasta_sequence_mismatch() -> None:
    bad = payload(fasta=b">MW179559.1\nACGTACGTACGTACGTACGA\n")
    report, _parsed = validate_payload(bad)
    assert report.status == "fail"
    assert "genbank_fasta_sequence_agree" in report.failures


def test_detects_xml_length_mismatch() -> None:
    bad_xml = (FIXTURES / "mw179559.xml").read_text(encoding="utf-8").replace("<INSDSeq_length>20</INSDSeq_length>", "<INSDSeq_length>21</INSDSeq_length>").encode()
    report, _parsed = validate_payload(payload(insdseq_xml=bad_xml))
    assert report.status == "fail"
    assert "genbank_xml_length_agree" in report.failures
