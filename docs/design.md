# Design

`nuccore-archive` archives NCBI Nucleotide records as immutable filesystem snapshots. It intentionally separates:

* base accession, for example `MW179559`;
* sequence version, for example `MW179559.1`;
* retrieval snapshot, for example `2026-08-03T182100Z`.

This matters because NCBI annotations, references, links, and summaries can change even when the nucleotide sequence version does not.

## NCBI Interface

The application uses official Entrez E-utilities only. It does not scrape HTML pages. Current NCBI documentation says E-utility requests should use `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/`, sequence databases accept accession.version identifiers, and `nuccore` EFetch supports GenBank text (`rettype=gb` or `gbwithparts`), FASTA text, and INSDSeq XML (`rettype=gbc`, `retmode=xml`).

Rate limiting follows NCBI guidance: at most about 3 requests per second without an API key and 10 requests per second with one. Transient failures and 429/5xx responses are retried with exponential backoff.

## Storage Model

The archive root is explicit. Nucleotide data lives under `NCBI/Nucleotide/`, separate from `NCBI/BioProjects/`. The optional shared catalogue at `NCBI/catalog.tsv` is the only file outside the nucleotide namespace that this tool writes.

Record snapshots are installed through a staging directory under `.incomplete/`. Payloads are written as `.part` files, validated, checksummed, marked complete, then atomically moved into `snapshots/<timestamp>/`. Failed payloads are moved to `failed/<timestamp>/` for diagnosis.

## Validation

Validation compares GenBank, INSDSeq XML, FASTA, and ESummary identity and length. It also compares normalized sequences extracted from GenBank, XML, and FASTA. Sequence normalization is explicit: uppercase letters only, with GenBank coordinates and whitespace removed.

`validation.json` records each check, expected and observed values, warnings, failures, final status, normalized metadata, and the sequence SHA-256.

## Refresh And Deduplication

Rerunning a record command fetches the current NCBI payloads and compares their hashes to the latest verified snapshot for that exact accession-version.

If all core payload hashes match, no duplicate snapshot is created. An event file is written under `events/` to show the record was checked and unchanged.

If the accession resolves to a newer accession-version, a new version directory is created and the event is `sequence-version-changed`.

If the version is the same but payloads changed while FASTA did not, the event is `annotation-record-changed`. If FASTA changed, the event is `sequence-content-changed`.

## Relationship To SRA BioProject Downloader

The partner SRA project archives BioProject metadata and verified SRA Normalized objects. This project archives arbitrary nucleotide records. Shared patterns include argparse CLIs, setuptools `src/` layout, immutable metadata, atomic writes, checksum validation, dry runs, deterministic TSV output, explicit refreshes, and secret redaction.

A future common library could hold Entrez retry logic, atomic filesystem primitives, checksum helpers, TSV writing, command redaction, and validation report schemas. The biological data models should remain separate.
