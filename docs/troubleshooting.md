# Troubleshooting

## Invalid Accession Type

Assembly accessions such as `GCA_*` or `GCF_*`, BioProject accessions such as `PRJNA*`, BioSample accessions, and SRA run accessions are rejected. Use the appropriate NCBI workflow for those records.

## NCBI Rate Limits

Use `NCBI_EMAIL` and a meaningful `NCBI_TOOL`. Without an API key the client waits enough to stay near 3 requests per second. With `NCBI_API_KEY`, it waits enough to stay near 10 requests per second. HTTP 429 and server errors are retried.

## Failed Validation

Failed retrievals are not deleted. Look under:

```text
Nucleotide/records/<bucket>/<base>/<accession.version>/failed/<timestamp>/
```

The directory contains raw payloads and `validation.json` when validation reached that point.

## Safe Reruns

Rerun the same command. Complete snapshots are verified by checksums and validation status, not by filename alone. If payload hashes match, an unchanged event is recorded rather than creating a duplicate snapshot.

## Secrets

Do not pass API keys through shell history unless necessary. Prefer:

```bash
export NCBI_API_KEY=...
```

The application redacts API keys from stored URLs, provenance command captures, and logs.

## Exit Statuses

`0` success, `1` general failure, `2` invalid input/configuration, `3` required retrieval failure, `4` partial collection success, `5` validation failure, `130` interrupted.
