# Archive Layout

Assuming archive root `/Volumes/Bioinfo-1/NCBI`:

```text
NCBI/
├── BioProjects/
├── Nucleotide/
│   ├── records/
│   │   └── MW/
│   │       └── MW179559/
│   │           └── MW179559.1/
│   │               ├── snapshots/
│   │               │   └── 2026-08-03T182100Z/
│   │               ├── events/
│   │               ├── failed/
│   │               └── .incomplete/
│   ├── collections/
│   │   └── NUCSET_000001_anopheles_rdna_igs_senegal/
│   └── logs/
└── catalog.tsv
```

The first two characters of the base accession form the record bucket. Buckets are uppercase.

Each complete record snapshot contains:

```text
record.gb
record.insdseq.xml
sequence.fasta
summary.json
links.json
provenance.json
validation.json
SHA256SUMS
complete.json
```

Collection directories contain:

```text
collection.yaml
accessions.requested.txt
manifest.tsv
metadata/
  snapshot.json
  raw/
  derived/
  archive/
materialized/
logs/
```

`manifest.tsv` points back to canonical snapshots under `Nucleotide/records/`.
