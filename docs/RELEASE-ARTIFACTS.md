# Release artifacts, recovery and backup

[English](RELEASE-ARTIFACTS.md) | [Português (Brasil)](RELEASE-ARTIFACTS.pt-BR.md)

## What the release contains

| File | Purpose |
|---|---|
| `agent_routing_lab-0.0.1-py3-none-any.whl` | Installable package (harness, cascade, deployment, adapters, memory, observability, simulation, benchmark) |
| `agent_routing_lab-0.0.1.tar.gz` | Source distribution |
| `SHA256SUMS`, `MANIFEST.json` | Hashes of the two files above, the source commit, and the list of what is not included |

The wheel is bit-reproducible: two builds from the same commit with the same `SOURCE_DATE_EPOCH` gave the same hash. The source distribution has identical member contents across builds; only its gzip metadata differs. Publish the files from one build and keep the manifest with them.

Build from a clean checkout of the tag:

```bash
python -m pip install build
SOURCE_DATE_EPOCH=1764806400 python -m build --sdist --wheel --outdir dist .
python scripts/release_manifest.py --dist dist --commit <TAG_COMMIT_SHA> --version 0.0.1
```

`SOURCE_DATE_EPOCH` is a fixed timestamp (`1764806400`, 2025-12-04 00:00 UTC) used to make builds reproducible. It is not the release date. Use the same value in every rebuild that must produce the same files.

## What the release does not contain, and why

| Item | Reason | How to obtain it |
|---|---|---|
| Trained Phase 2 package (`routerbench-phase2.zip`, 494,928,813 bytes) | The RouterBench dataset, from which the artifacts derive, declares **no license**. Redistribution is not authorized | Recovery procedure below |
| Upstream FrugalGPT and LLM Routing Engine source | Referenced, not copied. Cloned by the operator at pinned commits | Pinned commits in the README and `THIRD-PARTY-NOTICES.md` |
| MiniLM embedding snapshot and DistilBERT tokenizer | Apache-2.0, but provisioned at a pinned revision with hash checks; not needed in the package | `scripts/provision_phase2_embedding.py` and `scripts/provision_phase2_frugalgpt.py` |
| Provider credentials | Never stored | Operator's secret store, session only |
| Held-out (test) data | Never used or distributed | Not applicable |

## Identifiers of the retained artifacts

| Artifact | SHA-256 | Note |
|---|---|---|
| Phase 2 package ZIP | `e6de2225849de3dc26e0e2019090284de91308aa462481a8501b0bc5f6a6c0c2` | 494,928,813 bytes |
| `provenance.json` | `220eb2bf1b8546e76be556185a8ff4223d3751c1554c691936e1b638a2377bbb` | Build attestation `75977158`; Rekor `4233982433` |
| Training log, run 47152552477 | `2035271019997818c17b692019300e1b57d5e0f02ccbaaee593bc0a22d62e572` | Committed in `docs/evidence/phase2-training/` |
| Corpus-gate log, run 46901600809 | `1187ddefca06ddac9e0421c74942f6bbdcd6b905c24da932f252f191ed23da33` | Committed in `docs/evidence/phase2-training/` |
| Backup bundle (see below) | `aa361ed8255693440ed3d54dba50ef681f2a66f973e8d402cd9c4b65a885b59f` | 495,364,622 bytes |

## Recovery

1. **From GitHub (while retained):** `scripts/fetch_phase2_package.py` finds the newest unexpired preserved copy, `routerbench-phase2-trained-artifacts-preserved`, and accepts it only if the inner ZIP matches the SHA-256 above. The preserved copy expires on 2027-03-04 unless a PR verification run refreshes it.
2. **From the backup bundle:** extract the bundle, then run `sha256sum -c SHA256SUMS` inside the extracted folder. Every entry must show `OK`.
3. **Verify the package:** `python scripts/validate_phase2_artifacts.py --artifacts-dir <extracted package>` must print `"status": "valid"`.
4. **Verify the attestation:** `gh attestation verify provenance.json --repo oigorbrito/agent-routing-lab`.

## Backup bundle

`arl-backup-2026-12-04.zip` (495,364,622 bytes, SHA-256 `aa361ed8255693440ed3d54dba50ef681f2a66f973e8d402cd9c4b65a885b59f`) contains:

- `phase2/package/` — the package ZIP and `provenance.json`;
- `phase2/logs/` — the training log and the corpus-gate log;
- `phase2/MANIFEST.json`, `phase2/RESTORE.md`;
- `bloco2-run01/` — the run-01 evidence, with provider key labels redacted. The raw hashes of the originals are in `docs/evidence/bloco2/run-01/MANIFEST.json`;
- `SHA256SUMS` — hashes of every entry above.

This bundle is a private backup for the owner. It is not a release artifact and must not be published, because it contains the trained package.

**Status:** created and verified in this repository's operator environment. It is **not yet stored off the machine**. Copying it to independent storage is an operator action (see the consolidated request).
