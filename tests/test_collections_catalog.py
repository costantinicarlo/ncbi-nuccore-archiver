import csv
import json
from pathlib import Path

from ncbi_nuccore_archiver.catalog import rebuild_catalog
from ncbi_nuccore_archiver.collections import create_accession_collection, create_query_collection, validate_collection
from ncbi_nuccore_archiver.models import HttpResponse
from tests.test_records import FakeClient


class QueryClient(FakeClient):
    def esearch(self, **params):
        if params.get("term") == "test query" and params.get("idtype") == "acc":
            content = json.dumps({"esearchresult": {"count": "1", "idlist": ["MW179559.1"]}}).encode()
            return HttpResponse(content, 200, "application/json", "https://example.test/esearch")
        return super().esearch(**params)


def test_accession_collection_manifest_and_duplicates(tmp_path) -> None:
    accessions = tmp_path / "input.txt"
    accessions.write_text("# exact file preserved\nMW179559\nMW179559\n", encoding="utf-8")
    path, rows, snapshot = create_accession_collection(
        archive_root=tmp_path,
        collection_id="NUCSET_000001",
        name="Anopheles rDNA IGS Senegal",
        accessions_path=accessions,
        client=FakeClient(),
        command=[],
    )
    assert path.name == "NUCSET_000001_anopheles_rdna_igs_senegal"
    assert (path / "accessions.requested.txt").read_text(encoding="utf-8").startswith("# exact")
    assert (path / "metadata" / "derived" / "duplicate_accessions.tsv").is_file()
    assert len(rows) == 2
    assert snapshot["duplicates"] == {"MW179559": [2, 3]}
    assert validate_collection(path, tmp_path) == []
    with (path / "manifest.tsv").open(encoding="utf-8", newline="") as handle:
        manifest_rows = list(csv.DictReader(handle, delimiter="\t"))
    assert manifest_rows[0]["record_snapshot"].startswith("Nucleotide/records/MW/MW179559/MW179559.1/snapshots/")


def test_query_collection_freezes_accession_versions_and_raw_search(tmp_path) -> None:
    path, rows, snapshot = create_query_collection(
        archive_root=tmp_path,
        collection_id="NUCSET_000002",
        name="Anopheles ITS2",
        term="test query",
        client=QueryClient(),
        command=[],
        batch_size=100,
    )
    assert snapshot["resolved_accession_versions"] == ["MW179559.1"]
    assert (path / "metadata" / "raw" / "esearch_00000.json").is_file()
    assert rows[0]["resolved_accession_version"] == "MW179559.1"


def test_catalog_rebuild_indexes_records_collections_and_bioprojects(tmp_path) -> None:
    accessions = tmp_path / "input.txt"
    accessions.write_text("MW179559\n", encoding="utf-8")
    create_accession_collection(
        archive_root=tmp_path,
        collection_id="NUCSET_000003",
        name="Catalog Test",
        accessions_path=accessions,
        client=FakeClient(),
        command=[],
    )
    (tmp_path / "BioProjects" / "PRJNA831841").mkdir(parents=True)
    catalog = rebuild_catalog(tmp_path)
    text = catalog.read_text(encoding="utf-8")
    assert "nucleotide_record_snapshot" in text
    assert "nucleotide_collection" in text
    assert "bioproject_directory" in text
