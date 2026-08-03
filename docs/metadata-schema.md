# Metadata Schema

The schema identifiers are simple version strings embedded in each JSON file.

## Record `provenance.json`

Fields include:

```text
schema_version
tool_name
tool_version
retrieval_started_at
retrieval_completed_at
requested_accession
resolved_accession_version
entrez_uid
ncbi_database
retrieval_methods
request_parameters
source_endpoints
host_platform
python_version
command
status
```

`source_endpoints` are redacted. API keys are not stored.

## Record `validation.json`

Fields include:

```text
schema_version
status
checks
warnings
failures
normalized
```

`checks` contains named pass/fail results with expected and observed values. `normalized` contains manifest-ready fields, sequence checksum, and sequence normalization notes.

## Record `complete.json`

Completion metadata is written only after validation and checksumming. It includes the event type and parsed record data.

## Collection `metadata/snapshot.json`

Accession-list collections record requested counts, unique counts, duplicate line provenance, status counts, and creation/completion timestamps.

Query collections additionally record the exact query string, result count, batch size, raw query response count, and the frozen ordered accession-version list.

## Collection `manifest.tsv`

The manifest uses deterministic column order:

```text
collection_id
requested_accession
resolved_accession_version
base_accession
record_snapshot
organism
taxid
definition
sequence_length
molecule_type
topology
genbank_division
record_create_date
record_update_date
sequence_sha256
genbank_sha256
xml_sha256
fasta_sha256
bioproject_accessions
biosample_accessions
sra_accessions
pubmed_ids
assembly_accessions
retrieval_status
validation_status
error_message
```

Multiple values are separated with semicolons. TSV escaping is handled by Python's CSV writer with tab delimiters.
