# NCBI Nuccore Archiver

`nuccore-archive` creates durable local archives of NCBI Nucleotide (`nuccore`) records. It preserves complete timestamped snapshots rather than replacing old downloads, so a base accession, a sequence version, and a retrieval snapshot remain distinct.

The tool is designed as a sibling to `ncbi-sra-bioproject-downloader`: it uses the same ideas of immutable raw responses, normalized manifests, atomic installation, explicit validation, resumable reruns, and clear exit statuses, but it does not reuse the BioProject/SRA data model.

## Installation

Python 3.9 or newer is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

Set an NCBI contact email for real work:

```bash
export NCBI_EMAIL=researcher@example.org
export NCBI_TOOL=ncbi-nuccore-archiver
```

An API key can be provided through `NCBI_API_KEY` or `--api-key`. The key is redacted from logs, provenance files, and command captures.

## First Record

```bash
nuccore-archive record fetch MW179559 --archive-root /Volumes/Bioinfo-1/NCBI
```

An unversioned accession such as `MW179559` is resolved to the current exact accession-version, for example `MW179559.1`. The archive stores the snapshot under:

```text
NCBI/Nucleotide/records/MW/MW179559/MW179559.1/snapshots/<UTC timestamp>/
```

Each verified snapshot contains `record.gb`, `record.insdseq.xml`, `sequence.fasta`, `summary.json`, `links.json`, `provenance.json`, `validation.json`, `SHA256SUMS`, and `complete.json`. FASTA is included for convenience, but it is not sufficient archival metadata by itself.

`--dry-run` for record fetches still contacts NCBI and retrieves enough record payloads to report real resolution behavior, but it does not create archive directories or files.

## Collections

From an accession file:

```bash
nuccore-archive collection create \
  --collection-id NUCSET_000001 \
  --name anopheles_rdna_igs_senegal \
  --accessions accessions.txt \
  --archive-root /Volumes/Bioinfo-1/NCBI
```

From a frozen NCBI query:

```bash
nuccore-archive collection query \
  --collection-id NUCSET_000002 \
  --name anopheles_gambiae_its2 \
  --term '"Anopheles gambiae"[Organism] AND ITS2[Title]' \
  --archive-root /Volumes/Bioinfo-1/NCBI
```

Collections store the scientific reason for acquisition and point to canonical record snapshots through `manifest.tsv`. Optional FASTA materialization is available with `--materialize hardlink`, `symlink`, or `copy`; canonical data still remains under `Nucleotide/records/`.

## Validation And Catalogue

```bash
nuccore-archive record validate MW179559.1 --archive-root /Volumes/Bioinfo-1/NCBI
nuccore-archive collection validate NUCSET_000001 --archive-root /Volumes/Bioinfo-1/NCBI
nuccore-archive catalog rebuild --archive-root /Volumes/Bioinfo-1/NCBI
```

Exit statuses are `0` complete success, `1` general application failure, `2` invalid input/configuration, `3` required retrieval failure, `4` partial collection success, `5` validation failure, and `130` keyboard interruption.

## More Documentation

See:

* [Design](docs/design.md)
* [Archive layout](docs/archive-layout.md)
* [First collection tutorial](docs/tutorial-first-collection.md)
* [Refresh and versioning](docs/refresh-and-versioning.md)
* [Troubleshooting](docs/troubleshooting.md)
* [Metadata schema](docs/metadata-schema.md)

NCBI E-utilities documentation: <https://www.ncbi.nlm.nih.gov/books/NBK25497/> and EFetch formats: <https://www.ncbi.nlm.nih.gov/books/NBK25499/table/chapter4.T._valid_values_of__retmode_and/>
