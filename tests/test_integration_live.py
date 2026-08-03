import os

import pytest

from ncbi_nuccore_archiver.entrez_client import EntrezClient
from ncbi_nuccore_archiver.records import archive_record


@pytest.mark.skipif(os.getenv("NCBI_NUCCORE_LIVE_TESTS") != "1", reason="set NCBI_NUCCORE_LIVE_TESTS=1 to run live NCBI tests")
def test_live_mw179559_dry_run(tmp_path) -> None:
    client = EntrezClient(email=os.getenv("NCBI_EMAIL", ""), api_key=os.getenv("NCBI_API_KEY", ""))
    result = archive_record("MW179559", tmp_path, client=client, dry_run=True)
    assert result.resolved_accession_version.startswith("MW179559.")
    assert result.status == "dry-run"
