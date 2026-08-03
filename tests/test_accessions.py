import pytest

from ncbi_nuccore_archiver.accessions import normalize_accession, read_accession_lines, slugify, validate_collection_id
from ncbi_nuccore_archiver.exceptions import InvalidInputError


def test_normalize_accession_distinguishes_base_and_version() -> None:
    accession = normalize_accession("MW179559.1")
    assert accession.base == "MW179559"
    assert accession.version == "1"


def test_rejects_non_nucleotide_accessions() -> None:
    with pytest.raises(InvalidInputError):
        normalize_accession("PRJNA831841")
    with pytest.raises(InvalidInputError):
        normalize_accession("GCA_000001405.29")


def test_accession_file_preserves_duplicates(tmp_path) -> None:
    path = tmp_path / "accessions.txt"
    path.write_text("# comment\nMW179559\n\nMW179559\nmw179559.1\n", encoding="utf-8")
    content, requested, duplicates = read_accession_lines(path)
    assert content.startswith(b"# comment")
    assert requested == [(2, "MW179559"), (4, "MW179559"), (5, "mw179559.1")]
    assert duplicates == {"MW179559": [2, 4]}


def test_collection_id_and_slug_validation() -> None:
    assert validate_collection_id("NUCSET_000001") == "NUCSET_000001"
    assert slugify("Anopheles rDNA IGS Senegal") == "anopheles_rdna_igs_senegal"
    with pytest.raises(InvalidInputError):
        validate_collection_id("../bad")
