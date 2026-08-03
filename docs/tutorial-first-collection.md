# Tutorial: First Collection

This walkthrough starts with the NCBI Nucleotide accession `MW179559`.

## 1. Fetch One Record

```bash
export NCBI_EMAIL=researcher@example.org
nuccore-archive record fetch MW179559 --archive-root /Volumes/Bioinfo-1/NCBI
```

The command resolves `MW179559` to the current exact accession-version and archives GenBank, INSDSeq XML, FASTA, summary, links, provenance, validation, and checksums.

## 2. Inspect The Snapshot

```bash
find /Volumes/Bioinfo-1/NCBI/Nucleotide/records/MW/MW179559 -maxdepth 4 -type f
```

Read `validation.json` to see the identity, length, and sequence checks. Read `record.gb` for the full annotated record. Use `sequence.fasta` for downstream alignment only after keeping the full snapshot.

## 3. Create An Accession List

```text
# accessions.txt
MW179559
```

```bash
nuccore-archive collection create \
  --collection-id NUCSET_000001 \
  --name anopheles_rdna_igs_senegal \
  --accessions accessions.txt \
  --archive-root /Volumes/Bioinfo-1/NCBI
```

The original input file is preserved exactly as `accessions.requested.txt`. Duplicate requested accessions are reported in `metadata/derived/duplicate_accessions.tsv`.

## 4. Create A Query Collection

```bash
nuccore-archive collection query \
  --collection-id NUCSET_000002 \
  --name anopheles_gambiae_its2 \
  --term '"Anopheles gambiae"[Organism] AND ITS2[Title]' \
  --archive-root /Volumes/Bioinfo-1/NCBI
```

The query string, timestamp, raw ESearch pages, result count, and frozen ordered accession-version list are stored under collection metadata.

## 5. Validate

```bash
nuccore-archive validate \
  /Volumes/Bioinfo-1/NCBI/Nucleotide/collections/NUCSET_000001_anopheles_rdna_igs_senegal \
  --archive-root /Volumes/Bioinfo-1/NCBI
```

## 6. Inspect The Manifest

```bash
column -t -s $'\t' /Volumes/Bioinfo-1/NCBI/Nucleotide/collections/NUCSET_000001_anopheles_rdna_igs_senegal/manifest.tsv
```

The manifest includes stable columns for identity, organism, taxid, definition, sequence length, checksums, linked resources, retrieval status, validation status, and error message.

## 7. Refresh A Record

```bash
nuccore-archive record refresh MW179559 --archive-root /Volumes/Bioinfo-1/NCBI
```

If nothing changed, no duplicate payload snapshot is created. If the accession-version changes, a new version directory is created. If only annotation payloads changed, a new timestamped snapshot is installed under the same version.

## 8. Materialize FASTA

```bash
nuccore-archive collection create \
  --collection-id NUCSET_000003 \
  --name downstream_fasta_set \
  --accessions accessions.txt \
  --materialize hardlink \
  --archive-root /Volumes/Bioinfo-1/NCBI
```

Hard links are tried first and copied only if the filesystem does not support them. The canonical archive remains under `records/`.

## 9. Rebuild Catalogue

```bash
nuccore-archive catalog rebuild --archive-root /Volumes/Bioinfo-1/NCBI
```
