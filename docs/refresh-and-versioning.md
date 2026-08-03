# Refresh And Versioning

NCBI Nucleotide accessions have versions. `MW179559` is the base accession. `MW179559.1` is an exact sequence version.

A snapshot timestamp is a separate archival concept. It records when the complete annotated NCBI record was retrieved. Metadata can change while the accession-version stays the same.

## Record Refreshes

`record refresh` performs the same retrieval and validation work as `record fetch`, then compares payload hashes against the latest verified snapshot.

Outcomes:

* `unchanged`: GenBank, XML, FASTA, summary, and links hashes match. An event file is written and no duplicate snapshot is installed.
* `sequence-version-changed`: an unversioned accession now resolves to a different exact accession-version.
* `annotation-record-changed`: the exact accession-version is unchanged and FASTA is unchanged, but GenBank, XML, summary, or links changed.
* `sequence-content-changed`: FASTA changed under the same accession-version. This should be rare and is reported explicitly.

Exact accession-version input is strict. If the user asks for `MW179559.1`, the tool does not silently substitute `MW179559.2`.

## Collection Refreshes

Collection refreshes copy previous `manifest.tsv`, `accessions.requested.txt`, and `metadata/snapshot.json` into `metadata/archive/<timestamp>/` before writing refreshed products.

Query collections rerun the living query and freeze a new ordered accession-version list. A rerun of a query is not treated as the same dataset unless the original frozen list is reused.
