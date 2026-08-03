import json
from pathlib import Path

from ncbi_nuccore_archiver.models import HttpResponse
from ncbi_nuccore_archiver.records import archive_record
from ncbi_nuccore_archiver.validation import validate_snapshot

FIXTURES = Path(__file__).parent / "fixtures"


class FakeClient:
    def __init__(self, *, version="MW179559.1", fasta=None) -> None:
        self.version = version
        self.fasta = fasta
        self.calls = []

    def esearch(self, **params):
        self.calls.append(("esearch", params))
        if params.get("idtype") == "acc":
            content = json.dumps({"esearchresult": {"count": "1", "idlist": [self.version]}}).encode()
        else:
            content = json.dumps({"esearchresult": {"count": "1", "idlist": ["12345"]}}).encode()
        return HttpResponse(content, 200, "application/json", "https://example.test/esearch")

    def efetch(self, **params):
        self.calls.append(("efetch", params))
        rettype = params.get("rettype")
        if rettype == "gbwithparts":
            content = (FIXTURES / "mw179559.gb").read_bytes()
            if self.version != "MW179559.1":
                content = content.replace(b"MW179559.1", self.version.encode())
        elif rettype == "gbc":
            content = (FIXTURES / "mw179559.xml").read_bytes()
            if self.version != "MW179559.1":
                content = content.replace(b"MW179559.1", self.version.encode())
        else:
            content = self.fasta or (FIXTURES / "mw179559.fasta").read_bytes()
            if self.version != "MW179559.1":
                content = content.replace(b"MW179559.1", self.version.encode())
        return HttpResponse(content, 200, "text/plain", "https://example.test/efetch")

    def esummary(self, **params):
        self.calls.append(("esummary", params))
        content = json.dumps({"result": {"uids": ["12345"], "12345": {"accessionversion": self.version, "slen": 20}}}).encode()
        return HttpResponse(content, 200, "application/json", "https://example.test/esummary?api_key=secret")

    def elink(self, **params):
        self.calls.append(("elink", params))
        content = json.dumps({"linksets": [{"ids": ["12345"], "linksetdbs": []}]}).encode()
        return HttpResponse(content, 200, "application/json", "https://example.test/elink?api_key=secret")


def test_archive_record_installs_valid_snapshot_without_secret(tmp_path) -> None:
    result = archive_record("MW179559", tmp_path, client=FakeClient(), command=["nuccore-archive", "--api-key", "secret"])
    assert result.resolved_accession_version == "MW179559.1"
    assert result.snapshot_path is not None
    assert (result.snapshot_path / "record.gb").is_file()
    assert validate_snapshot(result.snapshot_path) == []
    provenance = (result.snapshot_path / "provenance.json").read_text(encoding="utf-8")
    assert "secret" not in provenance
    assert "REDACTED" in provenance


def test_safe_rerun_records_unchanged_event(tmp_path) -> None:
    first = archive_record("MW179559", tmp_path, client=FakeClient())
    second = archive_record("MW179559", tmp_path, client=FakeClient())
    assert second.status == "unchanged"
    assert second.snapshot_path == first.snapshot_path
    events = list(first.snapshot_path.parents[1].glob("events/*.json"))
    assert events


def test_sequence_version_change_gets_new_version_directory(tmp_path) -> None:
    first = archive_record("MW179559", tmp_path, client=FakeClient())
    second = archive_record("MW179559", tmp_path, client=FakeClient(version="MW179559.2"))
    assert first.snapshot_path is not None and second.snapshot_path is not None
    assert second.event == "sequence-version-changed"
    assert second.snapshot_path.parents[1].name == "MW179559.2"


def test_invalid_payload_is_quarantined(tmp_path) -> None:
    result = None
    bad_fasta = b">MW179559.1\nACGTACGTACGTACGTACGA\n"
    try:
        result = archive_record("MW179559", tmp_path, client=FakeClient(fasta=bad_fasta))
    except Exception as exc:
        assert "quarantined" in str(exc)
    assert result is None
    failed = list((tmp_path / "Nucleotide" / "records" / "MW" / "MW179559" / "MW179559.1" / "failed").glob("*"))
    assert failed
